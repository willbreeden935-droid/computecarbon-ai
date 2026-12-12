"""Quality-constrained, multi-objective model router with explanations.

Core idea: optimize the expected resources per SUCCESSFUL task, not per call.
If a cheap model fails, the work escalates to a stronger model, so its real
cost is cost_small + P(fail) x cost_fallback.

P(success) comes from benchmark results when available
(benchmarks/results.json). Otherwise it uses an ASSUMED logistic prior on
(capability tier - task difficulty). Results always say which one was used.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .estimator import catalog, estimate_call, CallEstimate, grid_mixes

QUALITY_LEVELS = {"basic": 0, "standard": 1, "high": 2}  # extra tiers of headroom required
PRIORITIES = {
    "balanced": {"cost": 1 / 3, "carbon": 1 / 3, "time": 1 / 3},
    "carbon": {"cost": 0.15, "carbon": 0.7, "time": 0.15},
    "cost": {"cost": 0.7, "carbon": 0.15, "time": 0.15},
    "speed": {"cost": 0.15, "carbon": 0.15, "time": 0.7},
}
BENCH = Path(__file__).resolve().parent.parent / "benchmarks" / "results.json"


@dataclass
class Constraints:
    quality: str = "standard"
    max_cost_usd: float | None = None
    max_seconds: float | None = None
    approved_providers: list[str] | None = None
    local_only: bool = False          # data-security requirement: data never leaves your hardware
    grid_zone: str | None = None      # only affects self-hosted models unless you control the region
    priority: str = "balanced"


def _measured_success() -> dict:
    if BENCH.exists():
        data = json.loads(BENCH.read_text())
        return {(r["model_id"], r["task_type"]): r["success_rate"] for r in data.get("summary", [])}
    return {}


def p_success(model_id: str, task_id: str, quality: str) -> tuple[float, str]:
    meas = _measured_success().get((model_id, task_id))
    if meas is not None:
        return meas, "measured"
    m = next(x for x in catalog()["models"] if x["id"] == model_id)
    t = next(x for x in catalog()["task_types"] if x["id"] == task_id)
    gap = m["capability_tier"] - t["difficulty"] - QUALITY_LEVELS[quality] * 0.5
    return 1 / (1 + math.exp(-1.6 * (gap + 0.5))), "assumed"


def _latency(est: CallEstimate, model_id: str) -> float:
    from ecologits.model_repository import models as repo  # tps / ttft observed by EcoLogits
    m = next(x for x in catalog()["models"] if x["id"] == model_id)
    prov, name = m["ecologits_id"].split("/", 1)
    prov = {"google": "google_genai"}.get(prov, prov)
    try:
        dep = repo.find_model(provider=prov, model_name=name).deployment
        tps, ttft = dep.tps or 60.0, dep.ttft or 1.0
    except Exception:
        tps, ttft = 60.0, 1.0
    return ttft + est.output_tokens / tps


@dataclass
class Option:
    model_id: str
    label: str
    p_success: float
    p_source: str
    est: CallEstimate
    seconds: float
    exp_cost: float = 0.0
    exp_kwh: float = 0.0
    exp_kg: float = 0.0
    exp_seconds: float = 0.0
    fallback: str | None = None
    score: float = 0.0
    excluded: str | None = None


def _fallback(task_id: str, quality: str, c: Constraints, opts: dict[str, Option]) -> Option | None:
    # most capable allowed model = escalation target
    allowed = [o for o in opts.values() if not o.excluded]
    return max(allowed, key=lambda o: (o.p_success, -o.est.cost_usd), default=None)


def recommend(task_id: str, constraints: Constraints | None = None,
              input_tokens: int | None = None, output_tokens: int | None = None) -> dict:
    c = constraints or Constraints()
    t = next(x for x in catalog()["task_types"] if x["id"] == task_id)
    tin = input_tokens or t["in_tokens"]
    tout = output_tokens or t["out_tokens"]
    opts: dict[str, Option] = {}
    for m in catalog()["models"]:
        est = estimate_call(m["id"], tin, tout, grid_zone=c.grid_zone if m["hosting"] == "local" else None)
        p, src = p_success(m["id"], task_id, c.quality)
        o = Option(m["id"], m["label"], p, src, est, _latency(est, m["id"]))
        if c.local_only and m["hosting"] != "local":
            o.excluded = "data must stay on your own hardware"
        elif c.approved_providers and m["provider"] not in c.approved_providers and m["hosting"] != "local":
            o.excluded = "provider not on your approved list"
        opts[m["id"]] = o

    fb = _fallback(task_id, c.quality, c, opts)
    for o in opts.values():
        if o.excluded:
            continue
        f = fb if fb and fb.model_id != o.model_id else None
        q = 1 - o.p_success
        o.fallback = f.model_id if f else None
        add = (lambda a, b: a + q * b) if f else (lambda a, b: a)
        o.exp_cost = add(o.est.cost_usd, f.est.cost_usd if f else 0)
        o.exp_kwh = add(o.est.energy_kwh.mid, f.est.energy_kwh.mid if f else 0)
        o.exp_kg = add(o.est.usage_kgco2e.mid, f.est.usage_kgco2e.mid if f else 0)
        o.exp_seconds = add(o.seconds, f.seconds if f else 0)
        final_success = o.p_success + (q * f.p_success if f else 0)
        if final_success < 0.9:
            o.excluded = "unlikely to reach the required quality even with escalation"
        elif o.p_success < 0.5:
            o.excluded = "fails too often on its own; escalation would do most of the work"
        elif c.max_cost_usd is not None and o.exp_cost > c.max_cost_usd:
            o.excluded = "over your cost limit"
        elif c.max_seconds is not None and o.exp_seconds > c.max_seconds:
            o.excluded = "slower than your time limit"

    ok = [o for o in opts.values() if not o.excluded]
    if not ok:
        return {"task": t, "recommended": None, "reason": "No model satisfies every constraint. Relax one limit.",
                "considered": [_row(o) for o in opts.values()]}
    w = PRIORITIES[c.priority]
    def norm(vals):
        lo, hi = min(vals), max(vals)
        return [0 if hi == lo else (v - lo) / (hi - lo) for v in vals]
    nc, nk, nt = norm([o.exp_cost for o in ok]), norm([o.exp_kg for o in ok]), norm([o.exp_seconds for o in ok])
    for o, a, b, d in zip(ok, nc, nk, nt):
        o.score = w["cost"] * a + w["carbon"] * b + w["time"] * d
    ok.sort(key=lambda o: o.score)
    best = ok[0]
    biggest = max((o for o in opts.values() if not o.excluded or True), key=lambda o: o.est.cost_usd)
    return {
        "task": t, "input_tokens": tin, "output_tokens": tout, "constraints": c.__dict__,
        "recommended": _row(best),
        "baseline_largest_model": _row(biggest),
        "savings_vs_largest": {
            "cost_usd": biggest.est.cost_usd - best.exp_cost,
            "kwh": biggest.est.energy_kwh.mid - best.exp_kwh,
            "kg_co2e": biggest.est.usage_kgco2e.mid - best.exp_kg,
        },
        "considered": [_row(o) for o in sorted(opts.values(), key=lambda o: (o.excluded is not None, o.score))],
        "explanation": explain(best, ok[1:3], biggest, t, c),
    }


def _row(o: Option) -> dict:
    return {"model_id": o.model_id, "label": o.label, "p_success": round(o.p_success, 3), "p_source": o.p_source,
            "cost_usd": o.est.cost_usd, "kwh_low": o.est.energy_kwh.low, "kwh_high": o.est.energy_kwh.high,
            "kg_low": o.est.usage_kgco2e.low, "kg_high": o.est.usage_kgco2e.high,
            "embodied_kg_mid": o.est.embodied_kgco2e.mid, "seconds": round(o.seconds, 1),
            "expected_cost_usd": o.exp_cost, "expected_kwh": o.exp_kwh, "expected_kg_co2e": o.exp_kg,
            "fallback": o.fallback, "excluded": o.excluded, "energy_status": o.est.energy_status,
            "cost_status": o.est.cost_status, "warnings": o.est.warnings}


def explain(best: Option, alts: list[Option], big: Option, t: dict, c: Constraints) -> str:
    lines = [
        f"Selected {best.label} for '{t['label']}' (priority: {c.priority}, quality: {c.quality}).",
        f"Chance it succeeds on the first try: {best.p_success:.0%} ({best.p_source}).",
    ]
    if best.fallback:
        lines.append(f"If it fails, the task escalates to {best.fallback}; expected figures below include that retry.")
    lines.append(f"Expected per successful task: ${best.exp_cost:.5f}, {best.exp_kwh * 1000:.3f} Wh, "
                 f"{best.exp_kg * 1000:.3f} g CO2e (energy range {best.est.energy_kwh.low*1000:.3f}-"
                 f"{best.est.energy_kwh.high*1000:.3f} Wh, modeled).")
    if big.model_id != best.model_id:
        lines.append(f"Versus always using {big.label}: saves ${big.est.cost_usd - best.exp_cost:.5f} and "
                     f"{(big.est.energy_kwh.mid - best.exp_kwh) * 1000:.3f} Wh per task.")
    if alts:
        lines.append("Runner-up options: " + ", ".join(a.label for a in alts) + ".")
    lines.append("This recommendation would change if: measured benchmark success rates differ from the "
                 "assumed tiers, provider prices change, or the provider's undisclosed hardware/location differs "
                 "from EcoLogits' assumptions.")
    return "\n".join(lines)


def compare_strategies(portfolio: dict[str, int], quality: str = "standard") -> list[dict]:
    """Modeled comparison of routing strategies across a task portfolio {task_id: count}."""
    from .estimator import model as get_model
    models = catalog()["models"]
    api = [m for m in models if m["hosting"] == "api"]
    largest = max(api, key=lambda m: m["price_out"])["id"]
    cheapest = min(api, key=lambda m: m["price_out"])["id"]
    res = {}
    for name in ("always_largest", "always_cheapest", "rule_based", "quality_constrained"):
        tot = {"cost_usd": 0.0, "kwh": 0.0, "kg_co2e": 0.0, "success": 0.0, "tasks": 0}
        for tid, n in portfolio.items():
            t = next(x for x in catalog()["task_types"] if x["id"] == tid)
            if name == "quality_constrained":
                r = recommend(tid, Constraints(quality=quality))["recommended"]
                cost, kwh, kg = r["expected_cost_usd"], r["expected_kwh"], r["expected_kg_co2e"]
                succ = 1.0 if r else 0.0
                mid = r["model_id"]
                fb = r["fallback"]
                ps = r["p_success"]
                succ = ps + (1 - ps) * (p_success(fb, tid, quality)[0] if fb else 0)
            else:
                if name == "always_largest":
                    mid = largest
                elif name == "always_cheapest":
                    mid = cheapest
                else:  # simple rule: difficulty <=2 small model, else mid-tier
                    mid = cheapest if t["difficulty"] <= 2 else "claude-sonnet-5-5"
                e = estimate_call(mid, t["in_tokens"], t["out_tokens"])
                cost, kwh, kg = e.cost_usd, e.energy_kwh.mid, e.usage_kgco2e.mid
                succ = p_success(mid, tid, quality)[0]
            tot["cost_usd"] += cost * n
            tot["kwh"] += kwh * n
            tot["kg_co2e"] += kg * n
            tot["success"] += succ * n
            tot["tasks"] += n
        tot["success_rate"] = tot.pop("success") / tot["tasks"]
        tot["per_success_cost_usd"] = tot["cost_usd"] / (tot["success_rate"] * tot["tasks"])
        tot["per_success_kwh"] = tot["kwh"] / (tot["success_rate"] * tot["tasks"])
        res[name] = tot
    return [{"strategy": k, **v, "status": "modeled (assumed success priors unless benchmarks exist)"}
            for k, v in res.items()]
