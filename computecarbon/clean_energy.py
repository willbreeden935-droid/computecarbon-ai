"""Clean Energy AI: cleaner-hour patterns, a cumulative impact simulator and everyday equivalencies.

Rules:
  * The cleaner-hour pattern is the average of the last 7 days of EIA-930-based hourly estimates for one
    balancing authority. It is a pattern, not a forecast, and it only matters for work whose timing YOU control
    (self-hosted models, batch jobs). A chat answer from ChatGPT or Claude runs when you ask, somewhere unknown.
  * Equivalencies use EPA's Greenhouse Gas Equivalencies Calculator factors and are comparisons of size only.
  * The simulator multiplies modeled per-answer ranges; it never attributes any weather event or climate impact
    to a person's AI use.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from zoneinfo import ZoneInfo

GRID = Path(__file__).parent / "data" / "grid"

EPA_SOURCE = {"name": "U.S. EPA Greenhouse Gas Equivalencies Calculator, Calculations and References (updated 2026-08-04)",
              "url": "https://www.epa.gov/energy/ghg-equivalencies-calculator-calculations-and-references"}
EQUIV = {  # metric tons CO2e per unit
    "miles_driven": {"t_per_unit": 3.93e-4, "label": "miles driven by an average gasoline car"},
    "smartphones_charged": {"t_per_unit": 1.24e-5, "label": "smartphone charges"},
    "gallons_gasoline": {"t_per_unit": 8.887e-3, "label": "gallons of gasoline burned"},
}

# Balancing authority -> time zone of most of its load (for showing hours in local time).
BA_TZ = {"AZPS": "America/Phoenix", "BPAT": "America/Los_Angeles", "CISO": "America/Los_Angeles", "CPLE": "America/New_York",
         "DUK": "America/New_York", "ERCO": "America/Chicago", "FPL": "America/New_York", "ISNE": "America/New_York",
         "MISO": "America/Chicago", "NYIS": "America/New_York", "PACE": "America/Denver", "PJM": "America/New_York",
         "SOCO": "America/New_York", "SWPP": "America/Chicago", "TVA": "America/Chicago"}
BA_NAME = {"DUK": "Duke Energy Carolinas", "CPLE": "Duke Energy Progress East", "PJM": "PJM", "MISO": "MISO", "SOCO": "Southern Co.",
           "TVA": "TVA", "FPL": "Florida Power & Light", "ERCO": "ERCOT (Texas)", "SWPP": "Southwest Power Pool", "CISO": "California ISO",
           "BPAT": "Bonneville", "NYIS": "New York ISO", "ISNE": "ISO New England", "PACE": "PacifiCorp East", "AZPS": "Arizona Public Service"}


def equivalencies(kg_co2e: float) -> dict:
    t = kg_co2e / 1000
    return {k: {"value": t / v["t_per_unit"], "label": v["label"]} for k, v in EQUIV.items()} | {"source": EPA_SOURCE}


def _parse(utc: str) -> dt.datetime:
    return dt.datetime.strptime(utc, "%m/%d/%Y %I:%M:%S %p").replace(tzinfo=dt.timezone.utc)


def hourly_pattern(ba: str, cache: dict | None = None) -> dict:
    """Average estimated grid intensity by local hour of day over the last 7 days, with the cleanest hours."""
    c = cache or json.loads((GRID / "eia930.json").read_text())
    ser = c["hourly_last_7_days"]["operational"].get(ba)
    if not ser:
        return {"ba": ba, "status": "unavailable"}
    tz = ZoneInfo(BA_TZ.get(ba, "UTC"))
    buckets: dict[int, list[float]] = {}
    for x in ser:
        h = _parse(x["utc"]).astimezone(tz).hour
        buckets.setdefault(h, []).append(x["g"])
    hours = [{"hour": h, "g_per_kwh": round(sum(v) / len(v), 1), "n": len(v)} for h, v in sorted(buckets.items())]
    ranked = sorted(hours, key=lambda x: x["g_per_kwh"])
    lo, hi = ranked[0]["g_per_kwh"], ranked[-1]["g_per_kwh"]
    return {"ba": ba, "name": BA_NAME.get(ba, ba), "timezone": str(tz), "hours": hours,
            "cleanest": [x["hour"] for x in ranked[:3]], "dirtiest": [x["hour"] for x in ranked[-3:]],
            "spread_pct": round(100 * (hi - lo) / hi, 1) if hi else None,
            "label": "estimated (EIA-930 net generation by fuel x documented emission factors), 7-day average pattern; not a forecast",
            "source": c["meta"]["source"], "latest_hour_utc": c["meta"].get("latest_hour_utc"),
            "applies_to": "work whose timing you control: self-hosted models, batch jobs, scheduled reports"}


def simulate(*, wh_per_answer: dict, answers_per_day: float, people: int = 1, days_per_year: int = 250, years: float = 1.0,
             kg_per_kwh: dict | None = None, ml_per_answer: dict | None = None) -> dict:
    """Cumulative modeled impact. Ranges multiply through; water stays None when not available."""
    n = answers_per_day * people * days_per_year * years
    kwh = {k: wh_per_answer[k] * n / 1000 for k in ("low", "central", "high")}
    g = kg_per_kwh or {"low": 0.03526, "central": 0.3844, "high": 0.69929}
    kg = {k: kwh[k] * g[k] for k in ("low", "central", "high")}
    water = {k: ml_per_answer[k] * n / 1000 for k in ("low", "central", "high")} if ml_per_answer else None
    return {"answers": n, "energy_kwh": kwh, "co2e_kg": kg, "water_l": water,
            "equivalencies_central": equivalencies(kg["central"]),
            "labels": {"energy": "modeled", "co2e": "modeled", "water": "modeled" if water else "unavailable"},
            "note": "Modeled from per-answer ranges. Comparisons show size only; no weather event or local harm is attributed to AI use."}
