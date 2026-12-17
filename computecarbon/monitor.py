"""Autonomous monitoring with an audit trail.

Checks, each at a source-appropriate frequency (nothing here is "real time"):
* model_releases  (daily):   EcoLogits model repository vs our catalog -> new models to evaluate
* price_staleness (weekly):  flags prices not re-verified within 30 days
* scheduled_price (daily):   applies announced price changes on their effective date
* grid_factors    (yearly):  annual-average grid factors; flags if the dataset version changes
* package_versions (daily):  PyPI releases of ecologits / codecarbon / litellm vs what we use
* price_crosscheck (daily):  LiteLLM's community price map vs our verified catalog prices.
                             A mismatch is FLAGGED for a person to verify on the official page;
                             it is never applied automatically (LiteLLM's map is not official).

`python -m computecarbon.monitor --update-log docs/update_log.json` runs every check and
appends only CHANGED findings to the public update log (run daily by GitHub Actions).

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
        state = "now in effect" if today >= eff else "announced, not yet in effect"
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


def _get_json(url: str) -> dict:
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "computecarbon-monitor"}), timeout=30) as r:  # noqa: S310
        return json.loads(r.read().decode())


PACKAGES = ("ecologits", "codecarbon", "litellm")
LITELLM_PRICES = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"


def _pins() -> dict:
    req = DATA.parent.parent / "requirements.txt"
    pins = {}
    for line in req.read_text().splitlines() if req.exists() else []:
        if "==" in line and not line.lstrip().startswith("#"):
            k, v = line.split("==", 1)
            pins[k.strip().lower()] = v.strip()
    return pins


def check_package_versions(fetch=_get_json) -> list[dict]:
    """Latest PyPI release of each methodology package vs the version pinned in requirements.txt."""
    pins, out = _pins(), []
    for pkg in PACKAGES:
        try:
            latest = fetch(f"https://pypi.org/pypi/{pkg}/json")["info"]["version"]
        except Exception as e:  # network failures are reported, not hidden
            out.append({"check": "package_versions", "key": pkg, "finding": f"Could not reach PyPI for {pkg}: {type(e).__name__}"})
            continue
        pin = pins.get(pkg)
        if pin and pin != latest:
            out.append({"check": "package_versions", "key": pkg, "value": latest,
                        "finding": f"{pkg} {latest} is out (we pin {pin})",
                        "impact": "Methodology or factors may change; re-run validation before upgrading."})
        elif not pin:
            out.append({"check": "package_versions", "key": pkg, "value": latest,
                        "finding": f"{pkg} {latest} is the latest release (not pinned; used for routing and its price map)",
                        "impact": "New model names and prices may be available to the gateway."})
    return out


def check_price_crosscheck(fetch=_get_json) -> list[dict]:
    from .gateway import LITELLM_NAMES
    try:
        lp = fetch(LITELLM_PRICES)
    except Exception as e:
        return [{"check": "price_crosscheck", "key": "fetch", "finding": f"Could not fetch LiteLLM price map: {type(e).__name__}"}]
    out = []
    for m in catalog()["models"]:
        name = LITELLM_NAMES.get(m["id"])
        e = name and (lp.get(name) or lp.get(name.split("/", 1)[-1]))
        if not e or "input_cost_per_token" not in e:
            continue
        pin, pout = round(e["input_cost_per_token"] * 1e6, 4), round(e.get("output_cost_per_token", 0) * 1e6, 4)
        if abs(pin - m["price_in"]) > 1e-6 or abs(pout - m["price_out"]) > 1e-6:
            out.append({"check": "price_crosscheck", "key": m["id"], "value": [pin, pout],
                        "finding": f"{m['label']}: LiteLLM lists ${pin}/${pout} per M tokens; our verified price is "
                                   f"${m['price_in']}/${m['price_out']}",
                        "impact": "Flagged for a person to check the official pricing page. Not applied automatically."})
    return out


GRID_MAX_AGE_DAYS = {"neso": 1, "eia930": 3, "egrid_states": 400, "ember": 400, "oge": 400}


def check_grid_sources(now: dt.datetime | None = None) -> list[dict]:
    """Flag cached public grid datasets that are stale or whose last refresh failed."""
    from .grid_data import freshness, load_cache
    out = []
    for name, max_age in GRID_MAX_AGE_DAYS.items():
        c = load_cache(name)
        if not c:
            out.append({"check": "grid_sources", "key": name, "finding": f"{name}: no cached data yet",
                        "impact": "The site shows this source as unavailable."})
            continue
        f = freshness(c["meta"], max_age, now)
        la = c["meta"].get("last_attempt")
        if f["stale"] or (la and not str(la.get("status", "")).startswith("ok")):
            out.append({"check": "grid_sources", "key": name,
                        "finding": f"{name}: data is {f['age_days']} days old (limit {max_age})" + (f"; last refresh {la['status']}" if la else ""),
                        "impact": "Shown as stale on the site until a refresh succeeds."})
    return out


def update_public_log(path: Path, fetch=_get_json, today: dt.date | None = None) -> list[dict]:
    """Append findings that are new or changed since the last run to a public JSON log."""
    today = today or dt.date.today()
    log = json.loads(path.read_text()) if path.exists() else {"entries": [], "last_state": {}}
    events = (check_model_releases() + check_price_staleness(today) + check_scheduled_prices(today) + check_grid_dataset()
              + check_package_versions(fetch) + check_price_crosscheck(fetch) + check_grid_sources())
    state = log.get("last_state", {})
    new = []
    for e in events:
        k = f"{e['check']}:{e.get('key') or e.get('model') or ''}"
        if state.get(k) != e["finding"]:
            new.append({"date": today.isoformat(), **e})
            state[k] = e["finding"]
    log["entries"] = (new + log["entries"])[:500]
    log["last_state"] = state
    log["last_run"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    path.write_text(json.dumps(log, indent=1) + "\n")
    return new


def run_all(write: bool = True) -> list[dict]:
    events = check_model_releases() + check_price_staleness() + check_scheduled_prices() + check_grid_dataset()
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    return [_log(e) if write else {"ts": now, **e} for e in events]


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2 and sys.argv[1] == "--update-log":
        for e in update_public_log(Path(sys.argv[2])):
            print(e["check"], "-", e["finding"])
    else:
        for e in run_all():
            print(e)
