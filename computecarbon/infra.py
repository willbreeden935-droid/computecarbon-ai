"""Infrastructure evidence: cloud regions, provider PUE/WUE observations, grid factors.

Nothing here guesses a value.  Every lookup returns the value *and* the record it
came from (scope, period, definition, source), or an explicit status when the
provider reports nothing ("not_reported") or says the metric does not apply
("not_applicable").  Missing values are never turned into zero.

Fallback order for PUE/WUE: the exact cloud region -> the provider's geography
-> the provider's global/fleet figure.  The scope actually used is returned so
the user sees when a regional figure was not available.
"""
from __future__ import annotations

import json
from functools import lru_cache

from .estimator import DATA, grid_mixes

INFRA = DATA / "infra"

# AWS region code -> (display name, AWS geography used in AWS's PUE/WUE table,
#                     grid zone, ISO country).  Grid zone is a US state (eGRID 2023
#                     state average) or an ISO-3 country (EcoLogits/ADEME mix).
AWS_REGIONS: dict[str, tuple[str, str, str, str]] = {
    "us-east-1": ("US East (N. Virginia)", "North America", "US-VA", "USA"),
    "us-east-2": ("US East (Ohio)", "North America", "US-OH", "USA"),
    "us-west-1": ("US West (N. California)", "North America", "US-CA", "USA"),
    "us-west-2": ("US West (Oregon)", "North America", "US-OR", "USA"),
    "ca-central-1": ("Canada (Central)", "North America", "CAN", "CAN"),
    "ca-west-1": ("Canada West (Calgary)", "North America", "CAN", "CAN"),
    "sa-east-1": ("South America (São Paulo)", "Central/South America", "BRA", "BRA"),
    "eu-central-1": ("Europe (Frankfurt)", "Europe", "DEU", "DEU"),
    "eu-west-1": ("Europe (Ireland)", "Europe", "IRL", "IRL"),
    "eu-west-2": ("Europe (London)", "Europe", "GBR", "GBR"),
    "eu-west-3": ("Europe (Paris)", "Europe", "FRA", "FRA"),
    "eu-north-1": ("Europe (Stockholm)", "Europe", "SWE", "SWE"),
    "af-south-1": ("Africa (Cape Town)", "Africa", "ZAF", "ZAF"),
    "ap-south-1": ("Asia Pacific (Mumbai)", "Asia Pacific", "IND", "IND"),
    "ap-south-2": ("Asia Pacific (Hyderabad)", "Asia Pacific", "IND", "IND"),
    "ap-southeast-1": ("Asia Pacific (Singapore)", "Asia Pacific", "SGP", "SGP"),
    "ap-southeast-2": ("Asia Pacific (Sydney)", "Asia Pacific", "AUS", "AUS"),
    "ap-southeast-3": ("Asia Pacific (Jakarta)", "Asia Pacific", "IDN", "IDN"),
    "ap-southeast-4": ("Asia Pacific (Melbourne)", "Asia Pacific", "AUS", "AUS"),
    "ap-southeast-7": ("Asia Pacific (Thailand)", "Asia Pacific", "THA", "THA"),
    "ap-northeast-1": ("Asia Pacific (Tokyo)", "Asia Pacific", "JPN", "JPN"),
    "ap-northeast-2": ("Asia Pacific (Seoul)", "Asia Pacific", "KOR", "KOR"),
    "ap-northeast-3": ("Asia Pacific (Osaka)", "Asia Pacific", "JPN", "JPN"),
    "cn-northwest-1": ("China (Ningxia)", "Asia Pacific", "CHN", "CHN"),
}

# eGRID 2023 state averages (kg CO2e/kWh, STC2ERTA) as already used in locations.json.
_US_STATE = {"US-VA": "VA", "US-OH": "OH", "US-CA": "CA", "US-OR": "OR"}


@lru_cache
def observations() -> dict:
    return json.loads((INFRA / "efficiency_observations.json").read_text(encoding="utf-8"))


def _latest(provider: str, metric: str, *, name: str | None = None, region_code: str | None = None,
            scope: str | None = None) -> dict | None:
    """Most recent record (reported or explicitly not-applicable) for one entity."""
    rows = [o for o in observations()["observations"] if o["provider"] == provider and o["metric"] == metric
            and (region_code is None or o["region_code"] == region_code)
            and (name is None or o["name"] == name) and (scope is None or o["scope"] == scope)]
    rows = [o for o in rows if o["status"] != "not_reported"]
    if not rows:
        return None
    # AWS CY2025 > CY2024; Microsoft FY25 > FY24; Google TTM preferred over a single quarter.
    def key(o):
        p = o["period"]
        return (p.startswith("TTM"), p)
    return sorted(rows, key=key)[-1]


def efficiency(provider: str, region_code: str | None = None, geography: str | None = None) -> dict:
    """PUE and WUE for a provider/region with the evidence trail and fallback reason."""
    out = {}
    if provider == "aws" and region_code in AWS_REGIONS and geography is None:
        geography = AWS_REGIONS[region_code][1]
    for metric in ("pue", "wue"):
        tried = []
        rec = None
        if region_code:
            rec = _latest(provider, metric, region_code=region_code)
            tried.append(f"region {region_code}")
        if rec is None and geography:
            rec = _latest(provider, metric, name=geography, scope="geography")
            tried.append(f"geography {geography}")
        if rec is None:
            rec = (_latest(provider, metric, name="Global", scope="geography")
                   or _latest(provider, metric, scope="fleet"))
            tried.append("global")
        if rec is None:
            out[metric] = {"value": None, "status": "unavailable", "scope_used": None, "tried": tried,
                           "note": f"{provider} publishes no {metric.upper()} we could import."}
            continue
        used = rec["region_code"] or rec["name"]
        fell_back = len(tried) > 1
        out[metric] = {**rec, "scope_used": used, "tried": tried, "fallback": fell_back,
                       "note": (f"No {metric.upper()} published for {tried[0]}; using {rec['scope']} '{rec['name']}' ({rec['period']})."
                                if fell_back else f"{rec['scope']} '{rec['name']}' ({rec['period']}).")}
    return out


@lru_cache
def _locs() -> dict:
    return json.loads((DATA / "locations.json").read_text())["locations"]


def grid_factor(zone: str) -> dict:
    """Annual-average location-based grid factor for a zone, with source and its water companion.

    Returns kg CO2e/kWh plus the EcoLogits/ADEME indirect (electricity generation)
    water factor in L/kWh where available.
    """
    mixes = grid_mixes()
    if zone in _US_STATE:
        loc = _locs()[_US_STATE[zone]]
        return {"zone": zone, "kg_per_kwh": loc["kg_per_kwh"], "source": loc["grid_source"],
                "year": 2023, "method": "location-based annual average", "evidence": "provider-reported",
                "gen_water_l_per_kwh": mixes["USA"]["wue"],
                "gen_water_note": "US national mix (EcoLogits); state-level generation water not available"}
    m = mixes.get(zone)
    if not m:
        return {"zone": zone, "kg_per_kwh": None, "source": None, "status": "unavailable"}
    return {"zone": zone, "kg_per_kwh": m["gwp"], "source": "EcoLogits 0.12 electricity mix (ADEME Base Empreinte-derived), country annual average",
            "year": None, "method": "location-based annual average", "evidence": "provider-reported",
            "gen_water_l_per_kwh": m["wue"], "gen_water_note": "EcoLogits country mix water factor"}


def regions() -> list[dict]:
    """Every AWS region we can describe, with PUE/WUE evidence and grid factor."""
    out = []
    for code, (name, geo, zone, country) in AWS_REGIONS.items():
        eff = efficiency("aws", code)
        g = grid_factor(zone)
        out.append({"provider": "aws", "region_code": code, "name": name, "geography": geo, "country": country,
                    "grid_zone": zone, "kg_per_kwh": g["kg_per_kwh"], "grid_source": g["source"],
                    "pue": eff["pue"].get("value"), "pue_scope": eff["pue"].get("scope_used"),
                    "pue_period": eff["pue"].get("period"),
                    "wue": eff["wue"].get("value"), "wue_status": eff["wue"].get("status"),
                    "wue_scope": eff["wue"].get("scope_used"), "wue_period": eff["wue"].get("period")})
    return out


@lru_cache
def datacenters() -> dict:
    """Data center intelligence database (scripts/build_datacenter_db.py): sites with PUE/WUE/grid, and how each AI
    service option constrains where inference runs (location-evidence levels 1-5)."""
    return json.loads((DATA / "infra" / "datacenters.json").read_text())
