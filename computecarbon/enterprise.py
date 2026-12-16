"""Enterprise usage-log analysis: anonymize -> department totals -> substitution opportunities -> savings report.

Input: a CSV usage export with one row per request or per day/model/user, e.g.
    date,user,department,model,input_tokens,output_tokens,requests,cost_usd,task_type
Only `model` and token counts (or `requests`) are required. Columns that may hold prompt
or response text are dropped before anything else happens, and user ids are replaced by
salted hashes, so the report never contains content or names.

Every number carries a label. Cost is `provider-reported` when the log has it, otherwise
`modeled` from catalog prices. Energy/emissions are always `modeled` (EcoLogits ranges).
Savings use success rates that are `observed` (graded runs on this task type) when we have
at least `min_obs` of them, else `assumed` (catalog capability tier), and the range comes
from the Beta interval of that rate, so thin evidence gives a wide range.
"""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
from collections import defaultdict

from .adaptive import Beta
from .estimator import catalog, estimate_call
from .router import p_success

CONTENT_COLS = re.compile(r"prompt|content|message|text|completion|response|input$|output$|query|body", re.I)
ALIASES = {"input_tokens": ["input_tokens", "prompt_tokens", "tokens_in", "n_context_tokens_total", "input"],
           "output_tokens": ["output_tokens", "completion_tokens", "tokens_out", "n_generated_tokens_total", "output"],
           "requests": ["requests", "num_requests", "n_requests", "num_model_requests", "count"],
           "cost_usd": ["cost_usd", "cost", "amount", "spend", "usd"],
           "department": ["department", "dept", "team", "cost_center", "project", "project_id"],
           "user": ["user", "user_id", "email", "api_key_id", "api_key_name"],
           "model": ["model", "model_id", "model_name", "snapshot_id"],
           "task_type": ["task_type", "task", "use_case", "category"]}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def match_model(name: str) -> dict | None:
    n = _norm(name)
    best = None
    for m in catalog()["models"]:
        if _norm(m["id"]) in n or n in _norm(m["id"]):
            if best is None or len(m["id"]) > len(best["id"]):
                best = m
    return best


def anonymize(rows: list[dict], salt: str | None = None) -> tuple[list[dict], list[str]]:
    salt = salt or os.environ.get("COMPUTECARBON_SALT", "computecarbon")
    if not rows:
        return [], []
    cols = list(rows[0].keys())
    pick = {}
    for k, names in ALIASES.items():
        pick[k] = next((c for c in cols if c.strip().lower() in names), None)
    used = {v for v in pick.values() if v}
    dropped = [c for c in cols if c not in used and CONTENT_COLS.search(c)]
    out = []
    for r in rows:
        g = {k: (r.get(c) or "").strip() if c else "" for k, c in pick.items()}
        if g["user"]:
            g["user"] = "u-" + hashlib.sha256((salt + g["user"]).encode()).hexdigest()[:10]
        out.append(g)
    return out, dropped


def _f(x, default=0.0) -> float:
    try:
        return float(str(x).replace(",", "").replace("$", ""))
    except ValueError:
        return default


def analyze(csv_text: str, *, quality: str = "standard", observed: dict | None = None, min_obs: int = 10,
            months_in_log: float | None = None) -> dict:
    """observed: {(model_id, task_type): (successes, trials)} from graded runs (optional)."""
    rows, dropped = anonymize(list(csv.DictReader(io.StringIO(csv_text))))
    if not rows:
        return {"error": "The file has no rows."}
    observed = observed or {}
    models = {m["id"]: m for m in catalog()["models"]}
    tt_ids = {t["id"] for t in catalog()["task_types"]}
    dept = defaultdict(lambda: {"requests": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
                                "cost_reported": True, "kwh": [0.0, 0.0], "kg": [0.0, 0.0]})
    groups = defaultdict(lambda: {"requests": 0, "input_tokens": 0, "output_tokens": 0})
    unmatched = defaultdict(int)
    for r in rows:
        m = match_model(r["model"]) if r["model"] else None
        if not m:
            unmatched[r["model"] or "(blank)"] += 1
            continue
        req = int(_f(r["requests"], 1) or 1)
        it, ot = int(_f(r["input_tokens"])), int(_f(r["output_tokens"]))
        if not (it or ot):
            continue
        e = estimate_call(m["id"], max(1, it // req), max(1, ot // req))
        d = dept[r["department"] or "(no department)"]
        d["requests"] += req
        d["input_tokens"] += it
        d["output_tokens"] += ot
        if r["cost_usd"]:
            d["cost_usd"] += _f(r["cost_usd"])
        else:
            d["cost_usd"] += e.cost_usd * req
            d["cost_reported"] = False
        d["kwh"][0] += e.energy_kwh.low * req
        d["kwh"][1] += e.energy_kwh.high * req
        tot_kg = (e.usage_kgco2e.low * req, e.usage_kgco2e.high * req)
        d["kg"][0] += tot_kg[0]
        d["kg"][1] += tot_kg[1]
        tt = r["task_type"] if r["task_type"] in tt_ids else "email"
        g = groups[(r["department"] or "(no department)", m["id"], tt, bool(r["task_type"] in tt_ids))]
        g["requests"] += req
        g["input_tokens"] += it
        g["output_tokens"] += ot

    departments = []
    for name, d in sorted(dept.items(), key=lambda kv: -kv[1]["cost_usd"]):
        departments.append({"department": name, "requests": d["requests"], "input_tokens": d["input_tokens"],
                            "output_tokens": d["output_tokens"], "cost_usd": round(d["cost_usd"], 2),
                            "cost_label": "provider-reported (from your log)" if d["cost_reported"] else "modeled (catalog prices)",
                            "kwh_range": [round(d["kwh"][0], 3), round(d["kwh"][1], 3)],
                            "kg_co2e_range": [round(d["kg"][0], 3), round(d["kg"][1], 3)],
                            "energy_label": "modeled (EcoLogits)"})

    def rate(mid: str, tt: str) -> tuple[Beta, str]:
        s, n = observed.get((mid, tt), (0, 0))
        if n >= min_obs:
            return Beta(1 + s, 1 + n - s), f"observed ({s}/{n} graded runs)"
        p, _ = p_success(mid, tt, {"draft": "basic", "critical": "high"}.get(quality, quality))
        return Beta(max(.5, p * 4), max(.5, (1 - p) * 4)), "assumed (capability tier; no graded runs yet)"

    opps = []
    for (dname, mid, tt, tt_known), g in groups.items():
        n, it, ot = g["requests"], g["input_tokens"] / g["requests"], g["output_tokens"] / g["requests"]
        cur = estimate_call(mid, int(it), int(ot))
        cur_b, cur_src = rate(mid, tt)
        best = None
        for cid in models:
            if cid == mid:
                continue
            alt = estimate_call(cid, int(it), int(ot))
            if alt.cost_usd >= cur.cost_usd:
                continue
            b, src = rate(cid, tt)
            lo, hi = b.interval()
            if b.mean < cur_b.mean - 0.03:      # must be about as good as what they use now
                continue
            # failures are retried on the current model; savings per request with the success range
            def per_req(p, alt=alt):
                return cur.cost_usd - (alt.cost_usd + (1 - p) * cur.cost_usd)
            s_mid, s_lo, s_hi = per_req(b.mean) * n, per_req(lo) * n, per_req(hi) * n
            if s_mid <= 0:
                continue
            kwh_mid = (cur.energy_kwh.mid - (alt.energy_kwh.mid + (1 - b.mean) * cur.energy_kwh.mid)) * n
            if best is None or s_mid > best["usd_saved"]["mid"]:
                best = {"department": dname, "current_model": mid, "task_type": tt,
                        "task_type_label": "from your log" if tt_known else "assumed (no task column; treated as email)",
                        "requests": n, "suggested_model": cid,
                        "p_success_current": round(cur_b.mean, 3), "p_success_current_source": cur_src,
                        "p_success_suggested": [round(lo, 3), round(b.mean, 3), round(hi, 3)], "p_success_source": src,
                        "usd_saved": {"low": round(s_lo, 2), "mid": round(s_mid, 2), "high": round(s_hi, 2)},
                        "kwh_saved_mid": round(kwh_mid, 4),
                        "how": "Try the suggested model first; send failures back to the current model."}
        if best:
            opps.append(best)
    opps.sort(key=lambda o: -o["usd_saved"]["mid"])
    tot = {k: round(sum(o["usd_saved"][k] for o in opps), 2) for k in ("low", "mid", "high")}
    scale = 12 / months_in_log if months_in_log else None
    return {"rows_read": len(rows), "dropped_content_columns": dropped,
            "unmatched_models": dict(unmatched), "departments": departments, "opportunities": opps[:25],
            "savings_in_log_period_usd": tot,
            "savings_annualized_usd": {k: round(v * scale, 2) for k, v in tot.items()} if scale else None,
            "evidence_note": ("Savings ranges come from the uncertainty in each model's success rate. Rates marked "
                              "'assumed' are not measured; run a pilot on your own tasks to replace them with observed rates."),
            "privacy": "Prompt/response columns were dropped and user ids hashed before analysis; nothing is stored."}
