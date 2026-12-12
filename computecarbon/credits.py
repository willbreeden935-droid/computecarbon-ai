"""AI credit pools, usage meters, carbon budgets and team chargeback.

Companies buy AI capacity as prepaid credits or committed spend per provider
(e.g. an Anthropic or OpenAI commitment, cloud marketplace credits). This module
meters metered usage against those pools, projects when each runs out, shows
how routing extends runway, and adds a carbon budget plus an optional internal
carbon price for chargeback.

All usage here is metered with the same estimator as the rest of the platform,
so cost is provider-reported list price and energy/CO2e are modeled ranges.
An internal carbon fee is a management accounting tool; buying offsets is NOT
an emissions reduction and is reported separately.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

from .estimator import catalog, estimate_call, model
from .router import recommend, Constraints


@dataclass
class Pool:
    provider: str           # "Anthropic", "OpenAI", "Google"
    amount_usd: float
    start: dt.date
    end: dt.date

    @property
    def days(self) -> int:
        return max(1, (self.end - self.start).days)


@dataclass
class TeamUsage:
    team: str
    task_type: str
    per_day: float
    model_id: str


@dataclass
class Policy:
    carbon_budget_kg: float | None = None          # for the whole period
    internal_carbon_price_usd_per_t: float = 0.0   # shadow price for chargeback
    alert_thresholds: tuple = (0.5, 0.8, 1.0)


def _per_task(u: TeamUsage) -> dict:
    t = next(x for x in catalog()["task_types"] if x["id"] == u.task_type)
    e = estimate_call(u.model_id, t["in_tokens"], t["out_tokens"])
    return {"cost": e.cost_usd, "kwh": e.energy_kwh.mid, "kg": e.usage_kgco2e.mid,
            "provider": model(u.model_id)["provider"], "local": model(u.model_id)["hosting"] == "local"}


def _routed_per_task(u: TeamUsage) -> dict:
    r = recommend(u.task_type, Constraints())["recommended"]
    if r is None:
        return _per_task(u)
    return {"cost": r["expected_cost_usd"], "kwh": r["expected_kwh"], "kg": r["expected_kg_co2e"],
            "provider": model(r["model_id"])["provider"], "local": model(r["model_id"])["hosting"] == "local"}


def meter(pools: list[Pool], usage: list[TeamUsage], policy: Policy | None = None,
          today: dt.date | None = None) -> dict:
    policy = policy or Policy()
    today = today or dt.date.today()
    out_pools = []
    for p in pools:
        elapsed = min(p.days, max(0, (today - p.start).days))
        burn = sum(u.per_day * _per_task(u)["cost"] for u in usage if _per_task(u)["provider"] == p.provider)
        # never route to something costlier than today's choice
        routed_burn = sum(u.per_day * min(_per_task(u)["cost"], _routed_per_task(u)["cost"]) for u in usage
                          if _per_task(u)["provider"] == p.provider)
        used = burn * elapsed
        left = max(0.0, p.amount_usd - used)
        runout = (today + dt.timedelta(days=left / burn)) if burn > 0 else None
        routed_runout = (today + dt.timedelta(days=left / routed_burn)) if routed_burn > 0 else None
        pct = used / p.amount_usd if p.amount_usd else 0
        alerts = [f"{int(t*100)}% of credits used" for t in policy.alert_thresholds if pct >= t]
        status = "on track" if runout is None or runout >= p.end else \
            f"runs out {(p.end - runout).days} days before the period ends"
        out_pools.append({"provider": p.provider, "amount_usd": p.amount_usd, "used_usd": used, "left_usd": left,
                          "pct_used": pct, "daily_burn_usd": burn, "projected_runout": runout,
                          "runout_if_routed": routed_runout, "status": status, "alerts": alerts,
                          "status_label": "modeled"})
    teams: dict[str, dict] = {}
    for u in usage:
        pt = _per_task(u)
        days = max((p.days for p in pools), default=30)
        t = teams.setdefault(u.team, {"team": u.team, "cost": 0.0, "kwh": 0.0, "kg": 0.0})
        t["cost"] += pt["cost"] * u.per_day * days
        t["kwh"] += pt["kwh"] * u.per_day * days
        t["kg"] += pt["kg"] * u.per_day * days
    for t in teams.values():
        t["carbon_fee_usd"] = t["kg"] / 1000 * policy.internal_carbon_price_usd_per_t
    total_kg = sum(t["kg"] for t in teams.values())
    carbon = None
    if policy.carbon_budget_kg:
        carbon = {"budget_kg": policy.carbon_budget_kg, "projected_kg": total_kg,
                  "pct": total_kg / policy.carbon_budget_kg, "over": total_kg > policy.carbon_budget_kg}
    return {"pools": out_pools, "teams": sorted(teams.values(), key=lambda t: -t["cost"]), "carbon_budget": carbon,
            "offset_note": "Offsets or renewable certificates purchased against these emissions are reported "
                           "separately and are not counted as reductions."}
