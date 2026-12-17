"""Build the data center intelligence database (computecarbon/data/infra/datacenters.json).

Two tables:
  sites        provider-published data center campuses (Google) and cloud regions (AWS), plus Microsoft's published
               geographies, each with its latest published PUE/WUE, the grid factor for its area and a map point.
  processing   how each AI service or deployment option constrains WHERE inference runs, as a location-evidence
               level (1 verified facility ... 5 unknown), with the provider's own wording and a link.

Map points come from GeoNames (CC BY 4.0, via the geonamescache package) for a town named in the site's published
name. They mark the named town or county seat, never a building, and are never used to decide where a request ran.

Run: pip install geonamescache && python scripts/build_datacenter_db.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from computecarbon import infra  # noqa: E402

try:
    import geonamescache
except ImportError:
    sys.exit("pip install geonamescache (GeoNames city table, CC BY 4.0)")

RETRIEVED = "2026-12-17"
EGRID = json.loads((ROOT / "computecarbon" / "data" / "grid" / "egrid_states.json").read_text())
CITIES = geonamescache.GeonamesCache(min_city_population=500).get_cities()


def place(name: str, cc: str, admin1: str | None = None) -> dict:
    hits = [c for c in CITIES.values() if c["name"] == name and c["countrycode"] == cc and (admin1 is None or c["admin1code"] == admin1)]
    if not hits:
        raise SystemExit(f"GeoNames has no {name}, {cc} {admin1 or ''}")
    c = max(hits, key=lambda c: c["population"])
    return {"lat": round(c["latitude"], 3), "lon": round(c["longitude"], 3), "geonames_id": c["geonameid"], "place": f"{name}, {admin1 or cc}"}


# Google campus name (as Google publishes it) -> (town used for the map point, country, admin1, basis)
TOWN = "town named in the campus name"
SEAT = "county seat of the county named in the campus name"
NEAR = "nearest GeoNames town to the place named (Eemshaven is a port, not a town)"
GOOGLE_PLACES = {
    "Berkeley County, South Carolina": ("Moncks Corner", "US", "SC", SEAT),
    "Bristow, Virginia": ("Manassas", "US", "VA", "nearest GeoNames city (Bristow is not in the GeoNames 500+ table)"),
    "Changhua County, Taiwan": ("Changhua", "TW", None, SEAT),
    "Columbus, Ohio": ("Columbus", "US", "OH", TOWN),
    "Council Bluffs, Iowa": ("Council Bluffs", "US", "IA", TOWN),
    "Douglas County, Georgia": ("Douglasville", "US", "GA", SEAT),
    "Dublin, Ireland": ("Dublin", "IE", None, TOWN),
    "Eemshaven, Netherlands": ("Delfzijl", "NL", None, NEAR),
    "Fort Wayne, Indiana": ("Fort Wayne", "US", "IN", TOWN),
    "Fredericia, Denmark": ("Fredericia", "DK", None, TOWN),
    "Hamina, Finland": ("Hamina", "FI", None, TOWN),
    "Henderson, Nevada": ("Henderson", "US", "NV", TOWN),
    "Inzai, Japan": ("Inzai", "JP", None, TOWN),
    "Jackson County, Alabama": ("Scottsboro", "US", "AL", SEAT),
    "Lancaster, Ohio": ("Lancaster", "US", "OH", TOWN),
    "Lenoir, North Carolina": ("Lenoir", "US", "NC", TOWN),
    "Loudoun County, Virginia": ("Ashburn", "US", "VA", "a GeoNames town inside the county named (the county seat is not in the table)"),
    "Mayes County, Oklahoma": ("Pryor", "US", "OK", SEAT + " (Pryor Creek)"),
    "Mesa, Arizona": ("Mesa", "US", "AZ", TOWN),
    "Midlothian, Texas": ("Midlothian", "US", "TX", TOWN),
    "Montgomery County, Tennessee": ("Clarksville", "US", "TN", SEAT),
    "New Albany, Ohio": ("New Albany", "US", "OH", TOWN),
    "Omaha, Nebraska": ("Omaha", "US", "NE", TOWN),
    "Papillion, Nebraska": ("Papillion", "US", "NE", TOWN),
    "Quilicura, Chile": ("Quilicura", "CL", None, TOWN),
    "Red Oak, Texas": ("Red Oak", "US", "TX", TOWN),
    "Singapore": ("Singapore", "SG", None, TOWN),
    "St. Ghislain, Belgium": ("Saint-Ghislain", "BE", None, TOWN),
    "Storey County, Nevada": ("Reno", "US", "NV", "nearest GeoNames city to Storey County (its seat is below the table's size limit)"),
    "The Dalles, Oregon": ("The Dalles", "US", "OR", TOWN),
}
# AWS names a city for most regions; for the rest it names a state or country only.
AREA = "AWS names only a state or country; marker at a city in that area, for the map only"
AWS_PLACES = {
    "us-east-1": ("Ashburn", "US", "VA", AREA + " (Northern Virginia)"), "us-east-2": ("Columbus", "US", "OH", AREA),
    "us-west-1": ("San Jose", "US", "CA", AREA + " (Northern California)"), "us-west-2": ("Portland", "US", "OR", AREA),
    "ca-central-1": ("Montréal", "CA", None, AREA + " (AWS: Canada Central)"), "ca-west-1": ("Calgary", "CA", None, "city named by AWS"),
    "sa-east-1": ("São Paulo", "BR", None, "city named by AWS"), "eu-central-1": ("Frankfurt am Main", "DE", None, "city named by AWS"),
    "eu-west-1": ("Dublin", "IE", None, AREA + " (Ireland)"), "eu-west-2": ("London", "GB", None, "city named by AWS"),
    "eu-west-3": ("Paris", "FR", None, "city named by AWS"), "eu-north-1": ("Stockholm", "SE", None, "city named by AWS"),
    "af-south-1": ("Cape Town", "ZA", None, "city named by AWS"), "ap-south-1": ("Mumbai", "IN", None, "city named by AWS"),
    "ap-south-2": ("Hyderabad", "IN", None, "city named by AWS"), "ap-southeast-1": ("Singapore", "SG", None, "city named by AWS"),
    "ap-southeast-2": ("Sydney", "AU", None, "city named by AWS"), "ap-southeast-3": ("Jakarta", "ID", None, "city named by AWS"),
    "ap-southeast-4": ("Melbourne", "AU", None, "city named by AWS"), "ap-southeast-7": ("Bangkok", "TH", None, AREA + " (Thailand)"),
    "ap-northeast-1": ("Tokyo", "JP", None, "city named by AWS"), "ap-northeast-2": ("Seoul", "KR", None, "city named by AWS"),
    "ap-northeast-3": ("Osaka", "JP", None, "city named by AWS"), "cn-northwest-1": ("Yinchuan", "CN", None, AREA + " (Ningxia)"),
}
GOOGLE_ZONE = {"US": None, "TW": "TWN", "IE": "IRL", "NL": "NLD", "DK": "DNK", "FI": "FIN", "JP": "JPN", "CL": "CHL", "SG": "SGP", "BE": "BEL"}
US_STATE = {"South Carolina": "US-SC", "Virginia": "US-VA", "Ohio": "US-OH", "Iowa": "US-IA", "Georgia": "US-GA", "Indiana": "US-IN",
            "Nevada": "US-NV", "Alabama": "US-AL", "North Carolina": "US-NC", "Oklahoma": "US-OK", "Arizona": "US-AZ", "Texas": "US-TX",
            "Tennessee": "US-TN", "Nebraska": "US-NE", "Oregon": "US-OR"}


def latest(obs, **k):
    rows = [o for o in obs if all(o.get(a) == b for a, b in k.items())]
    return max(rows, key=lambda o: o["period"]) if rows else None


def grid(zone: str | None) -> dict:
    if not zone:
        return {"kg_per_kwh": None, "grid_source": None}
    if zone.startswith("US-"):
        st = EGRID["states"].get(zone[3:])
        return {"grid_zone": zone, "kg_per_kwh": st and st["kg_co2e_per_kwh"], "grid_source": "EPA eGRID 2023 state average (location-based)"}
    g = infra.grid_factor(zone)
    return {"grid_zone": zone, "kg_per_kwh": g.get("kg_per_kwh"), "grid_source": g.get("source")}


def eff(o):
    if not o:
        return None
    return {k: o.get(k) for k in ("value", "status", "unit", "period", "water_type", "definition", "source_id", "original")}


def main():
    obs = infra.observations()["observations"]
    sources = infra.observations()["sources"]
    sites = []
    for name, (town, cc, a1, basis) in GOOGLE_PLACES.items():
        rows = [o for o in obs if o["provider"] == "google" and o["scope"] == "campus" and o["name"].startswith(name)]
        facilities = sorted({o["name"] for o in rows})
        state = name.split(", ")[-1]
        zone = US_STATE.get(state) if cc == "US" else GOOGLE_ZONE.get(cc)
        pue = [eff(latest(rows, name=f, metric="pue")) for f in facilities]
        sites.append({"id": "google:" + name.lower().replace(", ", "-").replace(" ", "-").replace(".", ""), "provider": "google",
                      "kind": "campus", "name": name, "facilities": facilities, "country": cc,
                      "pue": pue, "wue": None, "wue_note": "Google does not publish WUE per campus on its efficiency page (not zero).",
                      **grid(zone), "map": {**place(town, cc, a1), "basis": basis},
                      "location_meaning": "Google-published campus location (Level 1 site, but no public link from any AI request to it)"})
    for code, (town, cc, a1, basis) in AWS_PLACES.items():
        name, geo, zone, _ = infra.AWS_REGIONS[code]
        p = eff(latest(obs, provider="aws", region_code=code, metric="pue"))
        w = eff(latest(obs, provider="aws", region_code=code, metric="wue"))
        sites.append({"id": f"aws:{code}", "provider": "aws", "kind": "cloud_region", "name": name, "region_code": code,
                      "geography": geo, "country": cc, "pue": [p] if p else [], "wue": w,
                      "pue_note": None if p else "AWS did not publish a PUE for this region (shown as unavailable, see geography value).",
                      "geography_pue": eff(latest(obs, provider="aws", scope="geography", name=geo, metric="pue")),
                      **grid(zone), "map": {**place(town, cc, a1), "basis": basis},
                      "location_meaning": "A cloud region is several data centers in one metro or area; AWS does not say which building runs a request"})
    for geo in ("Americas", "EMEA", "Asia Pacific", "Global"):
        sites.append({"id": f"microsoft:{geo.lower().replace(' ', '-')}", "provider": "microsoft", "kind": "geography", "name": geo,
                      "pue": [eff(latest(obs, provider="microsoft", name=geo, metric="pue"))],
                      "wue": eff(latest(obs, provider="microsoft", name=geo, metric="wue")), "map": None,
                      "location_meaning": "Microsoft publishes efficiency by geography only, not by region or campus"})
    processing = json.loads((ROOT / "computecarbon" / "data" / "infra" / "ai_processing.json").read_text())
    out = {"version": RETRIEVED, "levels": processing["levels"], "sources": sources, "map_source": "GeoNames (CC BY 4.0) via geonamescache "
           + geonamescache.__version__, "sites": sites, "processing": processing["modes"],
           "rules": ["A map point marks the town or area a provider names, never a building.",
                     "Where a request ran is decided only by what the provider documents or logs (processing table), never by "
                     "the user's location, IP address, DNS, latency or traceroute.",
                     "Missing or not-applicable PUE/WUE is shown as unavailable, never zero."]}
    p = ROOT / "computecarbon" / "data" / "infra" / "datacenters.json"
    p.write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(f"{len(sites)} sites, {len(out['processing'])} processing modes -> {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
