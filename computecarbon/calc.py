"""Unit-checked environmental calculation engine (Pint).

Boundaries, in order (see METHODOLOGY.md, "Location-aware engine"):

  IT energy        = GPU energy + other server energy for the generation phase
                     (EcoLogits 0.12 method, *before* PUE).  Prefill (input tokens)
                     is not in the EcoLogits 0.12 boundary and is reported as an
                     excluded component, never silently added or zeroed.
  Facility energy  = IT energy x PUE                       (PUE applied once, here)
  Operational CO2e = facility energy x grid intensity       (location-based)
  Onsite water     = IT energy x WUE                        (WUE is per IT kWh; only
                     when a WUE with a matching definition exists)
  Generation water = facility energy x electricity water factor (separate)
  Embodied CO2e    = hardware share, reported separately, never added to operational

Each value is a low / central / high triple.  "central" is the midpoint of the
scenario range unless a better-supported value is given; it is not a probability-
weighted mean and the output says so.
"""
from __future__ import annotations

from dataclasses import dataclass

import pint

ureg = pint.UnitRegistry()
ureg.define("co2e = [co2e]")  # marker unit so g CO2e cannot be mixed with plain grams
Q = ureg.Quantity

ENERGY_PER_IT = ureg.kWh
G_CO2E = ureg.gram * ureg.co2e


class BoundaryError(ValueError):
    """Raised when a calculation would double count (e.g. PUE applied twice)."""


@dataclass(frozen=True)
class Triple:
    low: float
    central: float
    high: float

    @classmethod
    def of(cls, low: float, high: float | None = None, central: float | None = None) -> "Triple":
        high = low if high is None else high
        lo, hi = min(low, high), max(low, high)
        return cls(lo, (lo + hi) / 2 if central is None else central, hi)

    def map(self, f) -> "Triple":
        vals = sorted([f(self.low), f(self.high)])
        return Triple(vals[0], f(self.central), vals[1])

    def __mul__(self, o: "Triple") -> "Triple":
        if not isinstance(o, Triple):
            return Triple(self.low * o, self.central * o, self.high * o)
        c = [a * b for a in (self.low, self.high) for b in (o.low, o.high)]
        return Triple(min(c), self.central * o.central, max(c))

    def as_dict(self, unit: str) -> dict:
        return {"low": self.low, "central": self.central, "high": self.high, "unit": unit}


def convert(value: float, frm: str, to: str) -> float:
    """Unit conversion through Pint (Wh<->kWh, g<->kg, mL<->L, ...)."""
    return Q(value, frm).to(to).magnitude


def facility_energy(it_kwh: Triple, pue: Triple, *, it_boundary: str = "it") -> Triple:
    """Facility kWh = IT kWh x PUE.  Refuses input that already includes PUE."""
    if it_boundary != "it":
        raise BoundaryError("Energy already includes facility overhead (PUE); applying PUE again would double count.")
    if pue.low < 1.0:
        raise ValueError("PUE cannot be below 1.0")
    return (it_kwh * pue).map(lambda x: (Q(x, "kWh") * Q(1, "dimensionless")).to("kWh").magnitude)


def operational_co2e_g(facility_kwh: Triple, grid_kg_per_kwh: Triple) -> Triple:
    """Location-based operational emissions in g CO2e."""
    def one(e, f):
        return (Q(e, "kWh") * Q(f, "kg * co2e / kWh")).to(G_CO2E).magnitude
    return Triple(one(facility_kwh.low, grid_kg_per_kwh.low), one(facility_kwh.central, grid_kg_per_kwh.central),
                  one(facility_kwh.high, grid_kg_per_kwh.high))


def onsite_water_l(it_kwh: Triple, wue: dict | None) -> dict:
    """Onsite (data-center) water = IT kWh x WUE.  WUE must be per kWh of IT load.

    Returns a dict with status; value is None (not 0) when WUE is missing or N/A.
    """
    if not wue or wue.get("status") in (None, "unknown", "unavailable", "not_reported"):
        return {"status": "unknown", "value": None,
                "note": "No published WUE for this provider/region. Onsite water is unknown, not zero."}
    if wue["status"] == "not_applicable":
        return {"status": "not_applicable", "value": None,
                "note": "Provider reports no water used for cooling here (N/A). Shown as not applicable, not as a measured zero."}
    if wue.get("unit") != "L/kWh_IT":
        raise BoundaryError("WUE denominator must be IT energy (L per kWh of IT load).")
    w = wue["value"]
    wr = Triple.of(*wue["range"]) if wue.get("range") else Triple.of(w)
    v = (it_kwh * wr).map(lambda x: (Q(x, "kWh") * Q(1, "L/kWh")).to("L").magnitude)
    return {"status": "estimated", "value": v.as_dict("L"), "water_type": wue.get("water_type"),
            "note": f"IT energy x WUE {w} L/kWh ({wue.get('water_type')}, {wue.get('period')}, {wue.get('scope_used')})."}


def generation_water_l(facility_kwh: Triple, l_per_kwh: float | None) -> dict:
    if l_per_kwh is None:
        return {"status": "unknown", "value": None, "note": "No electricity-generation water factor for this grid."}
    v = facility_kwh.map(lambda e: (Q(e, "kWh") * Q(l_per_kwh, "L/kWh")).to("L").magnitude)
    return {"status": "modeled", "value": v.as_dict("L"),
            "note": f"Facility energy x {l_per_kwh} L/kWh (EcoLogits electricity-mix water factor). Kept separate from onsite water."}


def footprint(it_kwh: Triple, pue: Triple, grid: Triple, *, wue: dict | None = None,
              gen_water_l_per_kwh: float | None = None, embodied_g: Triple | None = None,
              market_factor_kg_per_kwh: float | None = None, market_factor_source: str | None = None) -> dict:
    fac = facility_energy(it_kwh, pue)
    co2 = operational_co2e_g(fac, grid)
    out = {
        "it_energy": it_kwh.map(lambda k: convert(k, "kWh", "Wh")).as_dict("Wh"),
        "facility_energy": fac.map(lambda k: convert(k, "kWh", "Wh")).as_dict("Wh"),
        "pue": pue.as_dict("ratio"),
        "co2e_location_based": co2.as_dict("g CO2e"),
        "onsite_water": onsite_water_l(it_kwh, wue),
        "generation_water": generation_water_l(fac, gen_water_l_per_kwh),
        "embodied_co2e": embodied_g.as_dict("g CO2e") if embodied_g else None,
        "central_meaning": "computed from the middle of each input range (model size midpoint, typical tokens, PUE and grid midpoints); not a probability-weighted mean",
    }
    if market_factor_kg_per_kwh is not None:
        if not market_factor_source:
            raise ValueError("A market-based factor needs a documented source (supplier or residual mix).")
        out["co2e_market_based"] = {**fac.map(lambda e: e * market_factor_kg_per_kwh * 1000).as_dict("g CO2e"),
                                    "source": market_factor_source}
    else:
        out["co2e_market_based"] = {"status": "not_computed",
                                    "note": "Needs a supplier-specific or residual-mix factor. Renewable certificates are not netted to zero."}
    return out
