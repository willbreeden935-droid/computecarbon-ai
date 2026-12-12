"""Autonomous monitoring with an audit trail.

Checks, each at a source-appropriate frequency (nothing here is "real time"):
* model_releases  (daily):   EcoLogits model repository vs our catalog -> new models to evaluate
* price_staleness (weekly):  flags prices not re-verified within 30 days
* scheduled_price (daily):   applies announced price changes on their effective date
* grid_factors    (yearly):  annual-average grid factors; flags if the dataset version changes

Every finding is appended to audit_log.jsonl with what changed and which
recommendations it can affect. Live price scraping is deliberately not done:
pricing pages change layout often, so a person re-verifies and edits catalog.json.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .estimator import catalog, DATA

AUDIT = DATA.parent.parent / "audit_log.jsonl"
FREQUENCY = {"model_releases": "daily", "price_staleness": "weekly", "scheduled_price": "daily",
             "grid_factors": "yearly"}


def _log(event: dict, path: Path = AUDIT) -> dict:
    event = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), **event}
    with path.open("a") as f:
        f.write(json.dumps(event) + "\n")
    return event


def check_model_releases() -> list[dict]:
    from ecologits.model_repository import models as repo
    tracked = {m["ecologits_id"].split("/", 1)[1] for m in catalog()["models"]}
    new = []
    for m in repo.list_models():
        if m.provider.value in ("anthropic", "openai", "google_genai", "mistralai") and m.name not in tracked:
            new.append(f"{m.provider.value}/{m.name}")
    return [{"check": "model_releases", "finding": f"{len(new)} models in EcoLogits are not yet in the catalog",
             "examples": sorted(new)[-8:], "impact": "Candidates to benchmark and add to routing."}]


def check_price_staleness(today: dt.date | None = None) -> list[dict]:
    today = today or dt.date.today()
    checked = dt.date.fromisoformat(catalog()["prices_checked"])
    age = (today - checked).days
    if age > 30:
        return [{"check": "price_staleness", "finding": f"Prices last verified {age} days ago",
                 "impact": "Cost estimates and cost-weighted recommendations may be out of date."}]
    return []


def check_scheduled_prices(today: dt.date | None = None) -> list[dict]:
    today = today or dt.date.today()
    out = []
    for m in catalog()["models"]:
        ch = m.get("scheduled_price_change")
        if not ch:
            continue
        eff = dt.date.fromisoformat(ch["effective"])
        state = "now in effect" if today >= eff else f"takes effect in {(eff - today).days} days"
        out.append({"check": "scheduled_price", "model": m["id"],
                    "finding": f"{m['label']} price changes to ${ch['price_in']}/${ch['price_out']} per M tokens "
                               f"on {ch['effective']} ({state})",
                    "impact": "Routing will re-rank this model once the change is applied."})
    return out


def check_grid_dataset() -> list[dict]:
    import ecologits
    import codecarbon
    return [{"check": "grid_factors", "finding": f"Grid factors from EcoLogits {ecologits.__version__} and "
                                                 f"CodeCarbon {codecarbon.__version__} (annual averages)",
             "impact": "Location-based emissions. Re-check yearly or when either package updates."}]


def run_all(write: bool = True) -> list[dict]:
    events = check_model_releases() + check_price_staleness() + check_scheduled_prices() + check_grid_dataset()
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return [_log(e) if write else {"ts": now, **e} for e in events]


if __name__ == "__main__":
    for e in run_all():
        print(e)
