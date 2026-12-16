"""Route a real task: classify -> choose model + escalation -> run through LiteLLM -> verify -> escalate -> record.

Plan-only mode (no keys or charges not allowed): returns the routing decision and its
expected cost/energy, makes no model call. Execution needs the provider key in the server
environment AND COMPUTECARBON_ALLOW_CHARGES=1 AND a per-request spending limit.

Success estimates come from observed outcomes when they exist (benchmark rows and live
runs with graded results or user feedback); otherwise from the catalog's assumed capability
tier, used as a weak prior and labeled "assumed".
"""
from __future__ import annotations

import os

from .adaptive import Learner, choose, complexity, format_ok
from .estimator import catalog, estimate_call
from .gateway import LITELLM_NAMES, Gateway, SpendLimitExceeded
from .router import p_success
from .runs import RunStore
from .task_interpreter import interpret

KEY_ENV = {"Anthropic": "ANTHROPIC_API_KEY", "OpenAI": "OPENAI_API_KEY", "Google": "GEMINI_API_KEY",
           "Mistral": "MISTRAL_API_KEY", "DeepSeek": "DEEPSEEK_API_KEY"}
QMAP = {"draft": "basic", "standard": "standard", "high": "high", "critical": "high"}
TARGET = {"draft": 0.7, "standard": 0.85, "high": 0.92, "critical": 0.97}


def available(models: list[dict] | None = None) -> list[dict]:
    """Catalog API models that have a LiteLLM name and whose provider key is set on the server."""
    out = []
    for m in models or catalog()["models"]:
        env = KEY_ENV.get(m["provider"])
        out.append({**m, "litellm": LITELLM_NAMES.get(m["id"]), "key_env": env,
                    "runnable": bool(env and os.environ.get(env) and LITELLM_NAMES.get(m["id"]))})
    return out


def plan(task: str, *, quality: str = "standard", priority: str = "balanced", store: RunStore | None = None,
         prompt_text: str | None = None, only_runnable: bool = False) -> dict:
    spec = interpret(task, prompt_text=prompt_text, quality=quality)
    level, why = complexity(prompt_text or task)
    cat = spec.category
    models = [m for m in available() if m["hosting"] == "api" and (m["runnable"] or not only_runnable)]
    if not models:
        return {"error": "No runnable models: add a provider key on the server (see API_SETUP.md)."}
    priors = {m["id"]: p_success(m["id"], cat, QMAP[quality])[0] for m in models}
    lr = Learner(priors=priors)
    for o in (store.outcomes() if store else []):
        lr.update(o["model"], o["category"], o["complexity"] or "medium", o["ok"])
    est = {m["id"]: estimate_call(m["id"], spec.input_tokens.central, spec.output_tokens.central) for m in models}
    usd = {k: v.cost_usd for k, v in est.items()}
    kwh = {k: v.energy_kwh.mid for k, v in est.items()}

    def norm(d):
        lo, hi = min(d.values()), max(d.values())
        return {k: 0.0 if hi == lo else (v - lo) / (hi - lo) for k, v in d.items()}
    nu, nk = norm(usd), norm(kwh)
    w = {"cost": (1, 0), "carbon": (0, 1), "electricity": (0, 1), "water": (0, 1), "balanced": (0.5, 0.5)}.get(priority, (0.5, 0.5))
    obj = {k: 0.01 + w[0] * nu[k] + w[1] * nk[k] for k in usd}
    cands = [{"id": m["id"], "cost": obj[m["id"]]} for m in models]
    c = choose(lr, cands, cat, level, target=TARGET[quality], detect=0.5)
    for k in ("start", "escalate_to"):
        if c.get(k):
            c[k + "_detail"] = {"usd": usd[c[k]], "kwh_mid": kwh[c[k]], "energy_label": "modeled (EcoLogits)",
                                "cost_label": next(m for m in models if m["id"] == c[k]).get("price_status")}
    return {"task_spec": spec.model_dump(), "complexity": level, "complexity_reasons": why, "decision": c,
            "candidates": [{"id": m["id"], "runnable": m["runnable"], "p_success_prior": round(priors[m["id"]], 3),
                            "usd": usd[m["id"]], "kwh_mid": kwh[m["id"]]} for m in models],
            "target_success": TARGET[quality], "verifier_detect_assumed": 0.5,
            "note": "Success estimates are assumed until runs are recorded; each graded run or user rating updates them."}


def execute(task: str, prompt: str, *, quality: str = "standard", priority: str = "balanced", spend_limit_usd: float = 0.05,
            store: RunStore | None = None, gateway: Gateway | None = None, simulate: bool = False, max_tokens: int = 800) -> dict:
    if not simulate and os.environ.get("COMPUTECARBON_ALLOW_CHARGES") != "1":
        raise PermissionError("Running models costs money. Set COMPUTECARBON_ALLOW_CHARGES=1 on the server first.")
    store = store or RunStore()
    p = plan(task, quality=quality, priority=priority, store=store, prompt_text=prompt, only_runnable=not simulate)
    if "error" in p:
        return p
    gw = gateway or Gateway(spend_limit_usd=spend_limit_usd, max_retries=1)
    chain = [p["decision"]["start"]] + ([p["decision"]["escalate_to"]] if p["decision"].get("escalate_to") else [])
    attempts = []
    for i, cid in enumerate(chain):
        try:
            r = gw.complete(LITELLM_NAMES[cid], [{"role": "user", "content": prompt}], max_tokens=max_tokens,
                            simulate=simulate, mock_text="Simulated reply (no model was called).")
        except (SpendLimitExceeded, RuntimeError) as e:
            attempts.append({"model": cid, "error": str(e)[:300]})
            store.add(source="routed", prompt=prompt, category=p["task_spec"]["category"], complexity=p["complexity"],
                      model=cid, attempt=i + 1, escalated_from=chain[i - 1] if i else None, simulated=int(simulate), error=str(e)[:300])
            break
        ok, reason = format_ok(r.text, prompt=prompt)
        rec = store.add(source="routed", prompt=prompt, category=p["task_spec"]["category"], complexity=p["complexity"], model=cid,
                        attempt=i + 1, escalated_from=chain[i - 1] if i else None, input_tokens=r.input_tokens,
                        output_tokens=r.output_tokens, reasoning_tokens=r.reasoning_tokens, latency_s=round(r.seconds, 3),
                        cost_usd=r.cost_usd, cost_label=r.price_source, kwh=r.kwh, kwh_label=r.energy_label,
                        verified=int(ok), verifier_reason=reason, simulated=int(simulate))
        attempts.append({"run_id": rec["id"], "model": cid, "text": r.text, "verified": ok, "verifier": reason,
                         "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "seconds": r.seconds,
                         "cost_usd": r.cost_usd, "kwh": r.kwh, "energy_label": r.energy_label})
        if ok:
            break
    final = next((a for a in reversed(attempts) if "text" in a), None)
    return {"plan": p, "attempts": attempts, "answer": final["text"] if final else None,
            "spent_usd": gw.summary()["spent_usd"], "simulated": simulate,
            "feedback": "POST /api/v1/route/feedback with run_id and ok=true/false to teach the router."}
