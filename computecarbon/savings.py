"""Enterprise savings calculator: current model choices vs quality-constrained routing."""
from __future__ import annotations

from .estimator import estimate_call, catalog
from .router import recommend, Constraints


def annual_savings(portfolio: list[dict], quality: str = "standard", priority: str = "balanced") -> dict:
    """portfolio: [{"task_type": "email", "per_month": 20000, "current_model": "claude-opus-5-5"}, ...]

    Returns MODELED annual figures. Success probabilities are assumed priors unless
    benchmark results exist; savings are only counted when routing keeps expected
    success >= the current model's.
    """
    rows, tot = [], {"current_cost": 0.0, "routed_cost": 0.0, "current_kwh": 0.0, "routed_kwh": 0.0,
                     "current_kg": 0.0, "routed_kg": 0.0}
    for p in portfolio:
        t = next(x for x in catalog()["task_types"] if x["id"] == p["task_type"])
        n = p["per_month"] * 12
        cur = estimate_call(p["current_model"], t["in_tokens"], t["out_tokens"])
        rec = recommend(p["task_type"], Constraints(quality=quality, priority=priority))["recommended"]
        if rec is None:
            rec_cost, rec_kwh, rec_kg, rec_id = cur.cost_usd, cur.energy_kwh.mid, cur.usage_kgco2e.mid, p["current_model"]
        else:
            rec_cost, rec_kwh, rec_kg, rec_id = rec["expected_cost_usd"], rec["expected_kwh"], rec["expected_kg_co2e"], rec["model_id"]
        r = {"task_type": t["id"], "tasks_per_year": n, "current_model": p["current_model"], "routed_model": rec_id,
             "current_cost": cur.cost_usd * n, "routed_cost": rec_cost * n,
             "current_kwh": cur.energy_kwh.mid * n, "routed_kwh": rec_kwh * n,
             "current_kg": cur.usage_kgco2e.mid * n, "routed_kg": rec_kg * n}
        rows.append(r)
        for k in tot:
            tot[k] += r[k]
    tot.update({"saved_cost": tot["current_cost"] - tot["routed_cost"],
                "saved_kwh": tot["current_kwh"] - tot["routed_kwh"],
                "saved_kg": tot["current_kg"] - tot["routed_kg"],
                "status": "modeled"})
    return {"rows": rows, "total": tot}
