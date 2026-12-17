"""DukeGPT Intelligence: institutional AI usage -> energy, carbon and savings, with every gap named.

DukeGPT is Duke University's university-managed AI platform (launched June 2025). Duke OIT
states publicly that it combines on-premises open-source models with cloud-based foundation
models and caps use at $1 per user per day. Duke has NOT published which models, how many
requests, which hardware or data centers, or any energy figures. This module therefore never
assumes any of those: it computes only from data a user imports, and marks the rest
"unavailable" with what would be needed to fill it (see DATA_REQUEST).

Import format: anonymized CSV, one row per request or per aggregated period. Every column is
optional except `model` and at least one token count:
    timestamp, model, input_tokens, output_tokens, cached_tokens, reasoning_tokens, requests,
    department, task_category, inference_region, hosting (on-prem|cloud), hardware,
    energy_wh, cost_usd, status (success|failure), task_id, attempt
Columns that could hold prompt or response text are dropped before anything else.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import re
from collections import defaultdict

from .enterprise import CONTENT_COLS, match_model
from .estimator import estimate_call

PUBLIC_FACTS = [
    {"fact": "DukeGPT is a secure, university-managed platform to explore and compare AI models.",
     "source": "https://oit.duke.edu/service/dukegpt/"},
    {"fact": "It combines on-premises open-source models with cloud-based foundation models.",
     "source": "https://oit.duke.edu/service/dukegpt/"},
    {"fact": "Use is capped at $1 per user per day; uploads under 10 MB; not for protected health information.",
     "source": "https://oit.duke.edu/service/dukegpt/"},
    {"fact": "Announced for availability in early June 2025.",
     "source": "https://today.duke.edu/2025/05/duke-expands-suite-secure-duke-managed-ai-services-openai"},
]

DATA_REQUEST = [
    {"item": "Model list with versions, and which run on-premises vs in the cloud", "why": "Energy per token depends mostly on model size and hardware",
     "privacy": "No personal data", "who": "Duke OIT AI platform team"},
    {"item": "Monthly request counts and input/output/cached/reasoning token totals per model", "why": "The core activity data; without it nothing can be totaled",
     "privacy": "Aggregate only; no prompts, no user IDs", "who": "OIT (gateway logs)"},
    {"item": "Department or school breakdown of the same totals (aggregated, minimum group size e.g. 10 users)", "why": "Department-level results",
     "privacy": "Aggregated to avoid identifying individuals", "who": "OIT"},
    {"item": "On-prem inference hardware: GPU model and count, servers, average utilization", "why": "Turns tokens into kWh for on-prem models",
     "privacy": "None", "who": "OIT Research Computing"},
    {"item": "Metered power or energy for the inference servers (PDU/IPMI/DCGM logs) and idle draw", "why": "Lets on-prem energy be measured instead of modeled",
     "privacy": "None", "who": "OIT data center operations"},
    {"item": "On-prem data center PUE (annual or monthly) and its measurement boundary", "why": "Facility overhead; applied once",
     "privacy": "None", "who": "Duke Facilities / OIT"},
    {"item": "Electricity supplier / tariff and any renewable energy purchases for that building", "why": "Location- vs market-based emissions",
     "privacy": "None", "who": "Duke Facilities, Sustainability office"},
    {"item": "Cloud providers and regions used for cloud models (e.g. Azure region)", "why": "Grid factor and provider PUE for cloud requests",
     "privacy": "None", "who": "OIT vendor management"},
    {"item": "Monthly AI service invoices by model (cost only)", "why": "Cost per completed task and savings in dollars",
     "privacy": "Contract terms may be confidential; totals suffice", "who": "OIT finance"},
    {"item": "Task category labels or a sample of anonymized task metadata (no text)", "why": "Matching tasks to the cheapest model that succeeds",
     "privacy": "Metadata only", "who": "OIT, with IRB guidance if user-level"},
    {"item": "Failure / retry / regeneration rates", "why": "Completed-task accounting includes failed attempts",
     "privacy": "Aggregate", "who": "OIT"},
    {"item": "Approval: data use agreement or IRB determination for using institutional logs in a master's project", "why": "Required before any real data is used",
     "privacy": "Governs everything above", "who": "Duke IRB / OIT security office"},
]

# Annual-average location-based grid factors (kg CO2e/kWh) usable without an API key. US-NC is the
# EPA eGRID 2023 North Carolina state rate if cached by the data workflow; otherwise unavailable.
_NAMED_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*b\b", re.I)


def _f(x):
    try:
        return float(str(x).replace(",", "").replace("$", ""))
    except (TypeError, ValueError):
        return None


def _grid_factor(region: str | None) -> dict:
    if not region:
        return {"kg_per_kwh": None, "status": "unavailable", "why": "no inference region in the data"}
    from . import infra
    from .grid_data import load_cache
    eg = load_cache("egrid_states") or {}
    code = region.strip().upper().replace("US-", "")
    if code in (eg.get("states") or {}):
        return {"kg_per_kwh": eg["states"][code]["kg_co2e_per_kwh"], "status": "annual average (EPA eGRID)",
                "source": eg.get("source")}
    g = infra.grid_factor(region if "-" in region or len(region) == 3 else f"US-{code}")
    if g.get("kg_per_kwh"):
        return {"kg_per_kwh": g["kg_per_kwh"], "status": "annual average", "source": g.get("source")}
    return {"kg_per_kwh": None, "status": "unavailable", "why": f"no grid factor for '{region}'"}


def _energy(model: str, it: int, ot: int, hosting: str | None) -> dict:
    """Modeled kWh per request (low, high) for a known catalog model or an open model with a size in its name."""
    m = match_model(model)
    if m:
        e = estimate_call(m["id"], it, ot)
        return {"low": e.energy_kwh.low, "high": e.energy_kwh.high, "status": "modeled (EcoLogits, includes provider PUE)",
                "matched": m["id"]}
    s = _NAMED_SIZE.search(model)
    if s:
        from .trace import _one
        p = float(s.group(1))
        a = {"tps": None, "ttft": None}
        # IT energy only; on-prem PUE is unknown, so give the range for PUE 1.1-1.8 (assumed)
        lo = _one(p, p, max(1, ot), a, 1.1, 0, 0, 0)["facility_kwh"]
        hi = _one(p, p, max(1, ot), a, 1.8, 0, 0, 0)["facility_kwh"]
        return {"low": lo, "high": hi, "status": f"modeled (EcoLogits method, {p:g}B parameters from the name; on-prem PUE 1.1-1.8 assumed)",
                "matched": None}
    return {"low": None, "high": None, "status": "unavailable (unknown model; give its parameter count)", "matched": None}


def analyze(csv_text: str, *, alt_model: str | None = None, alt_region: str | None = None) -> dict:
    rows = list(csv.DictReader(io.StringIO(csv_text)))
    if not rows:
        return {"error": "The file has no rows."}
    dropped = [c for c in rows[0] if CONTENT_COLS.search(c) and c.strip().lower() not in
               ("input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens")]
    cols = {c.strip().lower(): c for c in rows[0] if c not in dropped}
    get = lambda r, k: (r.get(cols[k]) or "").strip() if k in cols else ""  # noqa: E731

    tot = defaultdict(float)
    by_dept: dict[str, dict] = defaultdict(lambda: defaultdict(float))
    tasks: dict[str, dict] = {}
    times = []
    status_counts = defaultdict(int)
    energy_kinds, grid_kinds, unknown_models = set(), set(), defaultdict(int)
    alt = {"low": 0.0, "high": 0.0, "n": 0}
    for r in rows:
        model = get(r, "model")
        req = _f(get(r, "requests")) or 1
        it, ot = _f(get(r, "input_tokens")) or 0, _f(get(r, "output_tokens")) or 0
        if not model or not (it or ot):
            continue
        ts = get(r, "timestamp")
        if ts:
            try:
                times.append(dt.datetime.fromisoformat(ts.replace("Z", "+00:00")))
            except ValueError:
                pass
        measured = _f(get(r, "energy_wh"))
        if measured is not None:
            e_lo = e_hi = measured / 1000
            energy_kinds.add("measured (your telemetry)")
        else:
            e = _energy(model, int(it / req), int(ot / req), get(r, "hosting") or None)
            if e["low"] is None:
                unknown_models[model] += 1
                energy_kinds.add(e["status"])
                e_lo = e_hi = None
            else:
                e_lo, e_hi = e["low"] * req, e["high"] * req
                energy_kinds.add(e["status"])
        g = _grid_factor(get(r, "inference_region") or None)
        grid_kinds.add(g["status"])
        d = by_dept[get(r, "department") or "(not given)"]
        for k, v in (("requests", req), ("input_tokens", it), ("output_tokens", ot),
                     ("cached_tokens", _f(get(r, "cached_tokens")) or 0), ("reasoning_tokens", _f(get(r, "reasoning_tokens")) or 0),
                     ("cost_usd", _f(get(r, "cost_usd")) or 0)):
            d[k] += v
            tot[k] += v
        if e_lo is not None:
            for k, v in (("kwh_low", e_lo), ("kwh_high", e_hi)):
                d[k] += v
                tot[k] += v
            tot["tokens_with_energy"] += it + ot
            if g["kg_per_kwh"]:
                d["kg_low"] += e_lo * g["kg_per_kwh"]
                d["kg_high"] += e_hi * g["kg_per_kwh"]
                tot["kg_low"] += e_lo * g["kg_per_kwh"]
                tot["kg_high"] += e_hi * g["kg_per_kwh"]
                tot["kwh_with_grid_mid"] += (e_lo + e_hi) / 2
            if alt_model:
                a = estimate_call(alt_model, int(it / req), int(ot / req))
                alt["low"] += a.energy_kwh.low * req
                alt["high"] += a.energy_kwh.high * req
                alt["n"] += req
        st = get(r, "status").lower()
        if st:
            status_counts[st] += int(req)
        tid = get(r, "task_id")
        if tid:
            t = tasks.setdefault(tid, {"attempts": 0, "ok": False, "kwh_low": 0.0, "kwh_high": 0.0})
            t["attempts"] += int(req)
            t["ok"] = t["ok"] or st in ("success", "ok", "completed")
            if e_lo is not None:
                t["kwh_low"] += e_lo
                t["kwh_high"] += e_hi

    def per(k_num_lo, k_num_hi, denom, scale=1.0):
        if not denom or not tot.get(k_num_lo):
            return None
        return [tot[k_num_lo] / denom * scale, tot[k_num_hi] / denom * scale]

    tokens = tot["input_tokens"] + tot["output_tokens"]
    days = (max(times) - min(times)).total_seconds() / 86400 + 1 if len(times) > 1 else None
    done = [t for t in tasks.values() if t["ok"]]
    metrics = {
        "wh_per_1k_tokens": per("kwh_low", "kwh_high", tot["tokens_with_energy"], 1e6),
        "g_co2e_per_1k_tokens": per("kg_low", "kg_high", tot["tokens_with_energy"], 1e6) if tot.get("kg_low") else None,
        "wh_per_completed_task": ([sum(t["kwh_low"] for t in tasks.values()) / len(done) * 1000,
                                   sum(t["kwh_high"] for t in tasks.values()) / len(done) * 1000] if done else None),
        "annual_kwh": ([tot["kwh_low"] * 365 / days, tot["kwh_high"] * 365 / days] if days and tot.get("kwh_low") else None),
        "annual_t_co2e": ([tot["kg_low"] * 365 / days / 1000, tot["kg_high"] * 365 / days / 1000] if days and tot.get("kg_low") else None),
    }
    availability = {
        "energy": sorted(energy_kinds) or ["unavailable"],
        "grid_factor": sorted(grid_kinds) or ["unavailable"],
        "completed_tasks": "computed from task_id + status" if tasks else "unavailable (needs task_id and status columns; per-request figures shown instead)",
        "annualization": f"extrapolated from {days:.0f} days of data (assumed representative)" if days else "unavailable (needs timestamps)",
        "cost": "from your file" if tot["cost_usd"] else "unavailable (no cost_usd column)",
    }
    scenarios = []
    if alt_model and alt["n"] and tot.get("kwh_low"):
        scenarios.append({"scenario": f"Same requests on {alt_model}", "kwh": [alt["low"], alt["high"]],
                          "change_vs_now_kwh": [alt["low"] - tot["kwh_high"], alt["high"] - tot["kwh_low"]],
                          "note": "Assumes the alternative completes the same tasks; quality must be tested before switching."})
    if alt_region and tot.get("kwh_low"):
        g = _grid_factor(alt_region)
        if g["kg_per_kwh"]:
            scenarios.append({"scenario": f"Same energy in {alt_region}", "kg_co2e": [tot["kwh_low"] * g["kg_per_kwh"], tot["kwh_high"] * g["kg_per_kwh"]],
                              "grid": g, "note": "Only meaningful for work whose location Duke controls (on-prem or chosen cloud region)."})
        else:
            scenarios.append({"scenario": f"Same energy in {alt_region}", "status": g["status"], "why": g.get("why")})
    return {"rows": len(rows), "dropped_text_columns": dropped, "totals": {k: round(v, 6) for k, v in tot.items()},
            "tokens": tokens, "departments": {k: {kk: round(vv, 6) for kk, vv in v.items()} for k, v in by_dept.items()},
            "status_counts": dict(status_counts), "tasks": {"count": len(tasks), "completed": len(done)},
            "period_days": days, "metrics": metrics, "availability": availability, "unknown_models": dict(unknown_models),
            "scenarios": scenarios, "public_facts": PUBLIC_FACTS, "data_request": DATA_REQUEST,
            "disclaimer": "Results describe only the data you imported. Nothing about DukeGPT's real infrastructure or usage is assumed."}
