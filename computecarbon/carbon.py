"""Carbon accounting and regional (geographic) intelligence.

Rules enforced here (see METHODOLOGY.md):
* Location-based (annual average) accounting is the default. Marginal factors are
  NOT shipped because no defensible open marginal dataset is bundled; WattTime /
  Electricity Maps keys can be added later.
* PUE is applied once, inside the energy estimate (EcoLogits multiplies IT
  energy by PUE). Do not apply it again here: that would double-count cooling.
* Operational and embodied emissions are always reported separately.
* API requests are never pinned to a specific datacenter. Region comparisons
  are labeled "executable" only for self-hosted or cloud-region workloads you
  control.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path

from .estimator import grid_mixes, Range

COUNTRY_NAMES = {
    "WOR": "World average", "USA": "United States", "FRA": "France", "SWE": "Sweden", "NOR": "Norway",
    "DEU": "Germany", "GBR": "United Kingdom", "IRL": "Ireland", "NLD": "Netherlands", "FIN": "Finland",
    "CAN": "Canada", "CHE": "Switzerland", "ESP": "Spain", "POL": "Poland", "IND": "India", "CHN": "China",
    "JPN": "Japan", "KOR": "South Korea", "SGP": "Singapore", "AUS": "Australia", "BRA": "Brazil",
    "ZAF": "South Africa", "ISL": "Iceland",
}


def country_intensity(zone: str) -> float:
    """kg CO2e per kWh, annual average, from the EcoLogits mix table."""
    return grid_mixes()[zone]["gwp"]


@lru_cache
def cloud_regions() -> list[dict]:
    """Google Cloud region grid intensity (g CO2e/kWh) as packaged in CodeCarbon.

    Source column in the file: https://cloud.google.com/sustainability/region-carbon
    """
    import codecarbon
    p = Path(codecarbon.__file__).parent / "data" / "cloud" / "impact.csv"
    rows = []
    with p.open(encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            rows.append({"provider": "Google Cloud", "region": r["region"], "city": r["city"],
                         "country": r["country_name"], "g_per_kwh": float(r["impact"]), "source": r["source"]})
    return rows


def emissions(energy_kwh: Range, kg_per_kwh: float) -> Range:
    """Operational location-based emissions. energy_kwh must already include PUE."""
    return energy_kwh.scale(kg_per_kwh)


def rescale_to_zone(usage: Range, from_kg_per_kwh: float, to_zone: str) -> Range:
    return usage.scale(country_intensity(to_zone) / from_kg_per_kwh)


def region_options(energy_kwh_per_task: float, tasks: int, urgent: bool, residency: str | None = None) -> list[dict]:
    """Rank cloud regions for a workload you control. Returns kg CO2e for the batch."""
    out = []
    for r in cloud_regions():
        if residency == "US" and r["country"] != "USA":
            continue
        if residency == "EU" and r["country"] not in {"Finland", "Spain", "Belgium", "Germany", "Netherlands",
                                                       "France", "Italy", "Poland"}:
            continue
        out.append({**r, "kg_co2e": energy_kwh_per_task * tasks * r["g_per_kwh"] / 1000,
                    "executable": "only if you run the workload in this cloud region",
                    "note": "Annual-average factor. Hourly variation is not modeled without a live grid feed."
                            + ("" if urgent else " Non-urgent work could also shift to lower-carbon hours.")})
    return sorted(out, key=lambda x: x["kg_co2e"])
