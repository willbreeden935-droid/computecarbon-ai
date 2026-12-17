"""Free public electricity and carbon data, with the kind of each number spelled out.

Sources (no paid keys):
  * EIA-930 hourly balancing-authority data (net generation by fuel), from EIA's free six-month
    bulk files. We build an ESTIMATED, PRODUCTION-BASED, AVERAGE, OPERATIONAL (direct CO2) or
    LIFECYCLE (CO2e) intensity: sum(fuel MWh x factor) / sum(MWh). Imports are not traced, so
    this is what the BA's own plants emitted, not what its customers consumed.
  * Open Grid Emissions (Singularity Energy, CC BY 4.0): CONSUMPTION-BASED hourly/annual rates
    built on eGRID + EIA-930 with flow tracing. Historical, not live.
  * EPA eGRID: ANNUAL AVERAGE, location-based output emission rates by state and subregion.
  * NESO Carbon Intensity API (Great Britain): half-hourly FORECAST and (later) ACTUAL average
    intensity; a forecast is never shown as measured.
  * Ember yearly data: annual country emissions intensity (lifecycle-adjusted per Ember method).

Kinds used throughout:
  basis:    production | consumption
  type:     average | marginal
  scope:    operational (direct combustion) | lifecycle
  status:   measured | provider-reported | estimated | forecast | historical
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
from pathlib import Path

DATA = Path(__file__).parent / "data" / "grid"

# ---- emission factors (kg per MWh of net generation, i.e. g/kWh)
# Operational CO2: EIA CO2 coefficients (kg/MMBtu) x EIA Electric Power Annual Table 8.1 fleet-average
# operating heat rates for 2025 (coal 10,647, petroleum 10,969, natural gas 7,781 Btu/kWh).
#   coal  95.99 kg/MMBtu (all coal; bituminous 93.24 to lignite 98.27 gives the range)
#   gas   52.91 kg/MMBtu
#   oil   75.09 (residual) / 74.14 (distillate) kg/MMBtu
# Lifecycle CO2e: IPCC AR5 WG3 Annex III (2014) median life-cycle values; min-max of the literature
# range used as low/high where we treat the spread as uncertainty. Oil has no AR5 entry: operational x 1.15 (assumed).
FACTORS = {
    "coal":    {"operational": (993.0, 1022.0, 1046.0), "lifecycle": (740.0, 820.0, 910.0)},
    "gas":     {"operational": (370.0, 411.7, 450.0), "lifecycle": (410.0, 490.0, 650.0)},
    "oil":     {"operational": (813.0, 823.7, 830.0), "lifecycle": (935.0, 947.0, 955.0)},
    "nuclear": {"operational": (0.0, 0.0, 0.0), "lifecycle": (3.7, 12.0, 110.0)},
    "hydro":   {"operational": (0.0, 0.0, 0.0), "lifecycle": (1.0, 24.0, 2200.0)},
    "solar":   {"operational": (0.0, 0.0, 0.0), "lifecycle": (18.0, 48.0, 180.0)},
    "wind":    {"operational": (0.0, 0.0, 0.0), "lifecycle": (7.0, 11.0, 56.0)},
    "geothermal": {"operational": (0.0, 0.0, 0.0), "lifecycle": (6.0, 38.0, 79.0)},
    # storage discharge re-emits what charged it; counted as zero here and flagged
    "storage": {"operational": (0.0, 0.0, 0.0), "lifecycle": (0.0, 0.0, 0.0)},
    # unknown / other: could be anything from zero to gas-like; wide range on purpose
    "other":   {"operational": (0.0, 411.7, 1022.0), "lifecycle": (12.0, 490.0, 820.0)},
}
FACTOR_SOURCES = {
    "operational": "EIA CO2 emission coefficients (eia.gov/environment/emissions/co2_vol_mass.php) x EIA Electric Power Annual "
                   "Table 8.1 2025 average heat rates (eia.gov/electricity/annual/html/epa_08_01.html). CO2 only.",
    "lifecycle": "IPCC AR5 WG3 Annex III (2014), median and range of life-cycle gCO2e/kWh. Oil lifecycle is assumed.",
}
EIA_FUELS = [  # (substring of the EIA-930 column, our fuel)
    ("from Coal", "coal"), ("from Natural Gas", "gas"), ("from Nuclear", "nuclear"), ("from All Petroleum", "oil"),
    ("from Hydropower Excluding", "hydro"), ("from Pumped Storage", "storage"), ("from Solar with", "solar"),
    ("from Solar witho", "solar"), ("from Solar without", "solar"), ("from Wind with", "wind"), ("from Wind without", "wind"),
    ("from Battery Storage", "storage"), ("from Other Energy Storage", "storage"), ("from Unknown Energy Storage", "storage"),
    ("from Geothermal", "geothermal"), ("from Other Fuel", "other"), ("from Unknown Fuel", "other"),
    # older files
    ("from Solar", "solar"), ("from Wind", "wind"), ("from Hydropower", "hydro"), ("from Other", "other"),
]


def _num(x: str) -> float | None:
    x = (x or "").replace(",", "").strip()
    try:
        return float(x)
    except ValueError:
        return None


def parse_eia930(text: str, bas: set[str] | None = None) -> list[dict]:
    """Rows of an EIA930_BALANCE six-month file -> [{ba, utc, gen: {fuel: MWh}}]. Uses the
    EIA 'Adjusted' columns when present, falling back to the raw columns."""
    rdr = csv.reader(io.StringIO(text))
    head = [h.strip() for h in next(rdr)]
    idx = {h: i for i, h in enumerate(head)}
    fuelcols: dict[str, list[int]] = {}
    for h, i in idx.items():
        if not h.startswith("Net Generation (MW) from") or "(Imputed)" in h:
            continue
        adjusted = "(Adjusted)" in h
        for sub, fuel in EIA_FUELS:
            if sub in h:
                fuelcols.setdefault(fuel, []).append((i, adjusted))
                break
    out = []
    for r in rdr:
        if not r or (bas and r[idx["Balancing Authority"]] not in bas):
            continue
        gen = {}
        for fuel, cols in fuelcols.items():
            adj = [i for i, a in cols if a]
            use = adj if any(_num(r[i]) is not None for i in adj) else [i for i, a in cols if not a]
            vals = [_num(r[i]) for i in use if i < len(r)]
            vals = [v for v in vals if v is not None]
            if vals:
                gen[fuel] = gen.get(fuel, 0.0) + sum(vals)
        if gen:
            out.append({"ba": r[idx["Balancing Authority"]], "utc": r[idx["UTC Time at End of Hour"]], "gen": gen})
    return out


def intensity_from_mix(gen: dict[str, float], scope: str = "operational") -> dict:
    """g/kWh (= kg/MWh) from MWh by fuel. Negative net generation (e.g. storage charging) is excluded
    from the denominator and flagged. Returns low/central/high from the factor ranges."""
    pos = {f: v for f, v in gen.items() if v and v > 0}
    total = sum(pos.values())
    if total <= 0:
        return {"status": "unavailable", "reason": "no positive generation"}
    lo = sum(v * FACTORS.get(f, FACTORS["other"])[scope][0] for f, v in pos.items()) / total
    mid = sum(v * FACTORS.get(f, FACTORS["other"])[scope][1] for f, v in pos.items()) / total
    hi = sum(v * FACTORS.get(f, FACTORS["other"])[scope][2] for f, v in pos.items()) / total
    flags = []
    if any(v < 0 for v in gen.values()):
        flags.append("negative net generation (storage charging or station use) excluded")
    if pos.get("other", 0) / total > 0.05:
        flags.append(f"{pos['other'] / total:.0%} from other/unknown fuels: wide range")
    return {"g_per_kwh": round(mid, 1), "low": round(lo, 1), "high": round(hi, 1), "unit": "gCO2/kWh" if scope == "operational" else "gCO2e/kWh",
            "basis": "production", "type": "average", "scope": scope, "status": "estimated",
            "mix_share": {f: round(v / total, 4) for f, v in sorted(pos.items(), key=lambda kv: -kv[1])}, "flags": flags,
            "method": "EIA-930 net generation by fuel x documented emission factors", "factor_source": FACTOR_SOURCES[scope]}


def eia930_series(rows: list[dict], scope: str = "operational") -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for r in rows:
        x = intensity_from_mix(r["gen"], scope)
        if "g_per_kwh" in x:
            out.setdefault(r["ba"], []).append({"utc": r["utc"], "g": x["g_per_kwh"], "lo": x["low"], "hi": x["high"]})
    return out


def parse_neso(payload: dict) -> dict:
    """NESO /intensity payload -> one half-hour record; actual if published, else forecast."""
    d = payload["data"][0]
    it = d["intensity"]
    actual = it.get("actual")
    return {"zone": "GB", "from": d["from"], "to": d["to"], "g_per_kwh": actual if actual is not None else it.get("forecast"),
            "forecast": it.get("forecast"), "actual": actual, "index": it.get("index"),
            "status": "provider-reported (NESO estimate of actual)" if actual is not None else "forecast (NESO)",
            "basis": "GB national (see NESO methodology for imports and embedded generation)", "type": "average", "scope": "operational",
            "source": "NESO Carbon Intensity API (api.carbonintensity.org.uk), CC BY 4.0",
            "note": "NESO's 'actual' is itself an estimate from metered generation, not a direct emissions measurement."}


def parse_ember_yearly(text: str, countries: set[str] | None = None) -> dict[str, dict]:
    """Ember yearly long-format CSV -> latest annual emissions intensity per country (ISO-3)."""
    best: dict[str, dict] = {}
    for r in csv.DictReader(io.StringIO(text)):
        iso = r.get("ISO 3 code") or ""
        if not iso or (countries and iso not in countries) or r.get("Area type") != "Country or economy":
            continue
        if (r.get("Electricity source") or "").lower() != "total generation":
            continue
        v = _num(r.get("Emissions intensity (gCO2e/kWh)", ""))
        y = int(r["Year"])
        if v is not None and (iso not in best or y > best[iso]["year"]):
            best[iso] = {"iso3": iso, "area": r["Area"], "year": y, "g_per_kwh": v, "basis": "production", "type": "average",
                         "scope": "lifecycle", "status": "historical (annual)", "source": "Ember yearly electricity data (CC BY 4.0)"}
    return best


def load_cache(name: str) -> dict | None:
    p = DATA / f"{name}.json"
    return json.loads(p.read_text()) if p.exists() else None


def freshness(meta: dict, max_age_days: float, now: dt.datetime | None = None) -> dict:
    """Is a cached dataset stale? meta needs 'retrieved' (ISO time)."""
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        got = dt.datetime.fromisoformat(meta["retrieved"].replace("Z", "+00:00"))
    except Exception:
        return {"stale": True, "age_days": None, "reason": "no retrieval date"}
    age = (now - got).total_seconds() / 86400
    return {"stale": age > max_age_days, "age_days": round(age, 2), "max_age_days": max_age_days}
