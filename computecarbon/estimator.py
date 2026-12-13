"""Energy, carbon and water estimation for one AI model call.

Two methodologies, kept strictly separate (see METHODOLOGY.md):

* API models  -> MODELED with EcoLogits (MPL-2.0). We never claim to measure a
  provider's real electricity use. Results are ranges (min, max).
* Local models -> MEASURED with CodeCarbon / hardware telemetry when the
  benchmark harness has run them (see benchmarks/). Until then the EcoLogits
  datacenter figure is shown as a labeled proxy.

Every number carries a `status` label: measured | provider-reported | modeled |
assumed | unavailable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, asdict, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"


# EcoLogits' own provider defaults (ecologits/tracers/utils.py). These are ASSUMED
# locations: providers do not disclose where a given request runs.
PROVIDER_DEFAULT_ZONE = {"anthropic": "USA", "openai": "USA", "google": "USA", "mistralai": "SWE"}

STATUSES = ("measured", "provider-reported", "modeled", "assumed", "unavailable")


@dataclass
class Range:
    low: float
    high: float

    @property
    def mid(self) -> float:
        return (self.low + self.high) / 2

    def scale(self, k: float) -> "Range":
        return Range(self.low * k, self.high * k)

    def __add__(self, o: "Range") -> "Range":
        return Range(self.low + o.low, self.high + o.high)


def _rng(v) -> Range:
    if hasattr(v, "min"):
        return Range(float(v.min), float(v.max))
    return Range(float(v), float(v))


@dataclass
class CallEstimate:
    model_id: str
    input_tokens: int
    output_tokens: int
    energy_kwh: Range               # facility-level (IT energy x PUE)
    usage_kgco2e: Range             # operational, location-based
    embodied_kgco2e: Range          # hardware manufacturing share, reported separately
    water_l: Range
    cost_usd: float
    latency_s: float | None
    energy_status: str = "modeled"
    cost_status: str = "provider-reported"
    grid_zone: str = ""
    grid_kg_per_kwh: float = 0.0
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@lru_cache
def catalog() -> dict:
    return json.loads((DATA / "catalog.json").read_text())


def model(model_id: str) -> dict:
    for m in catalog()["models"]:
        if m["id"] == model_id:
            return m
    raise KeyError(f"Unknown model '{model_id}'. Known: {[m['id'] for m in catalog()['models']]}")


@lru_cache
def grid_mixes() -> dict[str, dict]:
    """Country electricity mixes shipped with EcoLogits (ADEME Base Empreinte-derived)."""
    import ecologits
    p = Path(ecologits.__file__).parent / "data" / "electricity_mixes.json"
    return {m["name"]: m for m in json.loads(p.read_text())["electricity_mixes"]}


def api_cost(m: dict, input_tokens: int, output_tokens: int) -> float:
    pin, pout = m["price_in"], m["price_out"]
    if m["id"] == "claude-haiku-5-5" and input_tokens > 100_000:
        pin, pout = 0.50, 2.50  # documented long-prompt tier
    return (input_tokens * pin + output_tokens * pout) / 1e6


def estimate_call(model_id: str, input_tokens: int, output_tokens: int,
                  grid_zone: str | None = None, pue: float | None = None,
                  electricity_usd_per_kwh: float = 0.15) -> CallEstimate:
    """Estimate one model call. grid_zone is an ISO-3 code ('USA', 'FRA', ...)."""
    from ecologits.estimations import text_impacts

    m = model(model_id)
    kw = {}
    if grid_zone is None and m.get("default_zone"):
        grid_zone = m["default_zone"]  # e.g. DeepSeek API, served from China
    if grid_zone is None and m["hosting"] == "local":
        grid_zone = "USA"  # default for self-hosted; override with the user's real location
    if grid_zone:
        kw["datacenter_location"] = grid_zone
    if pue:
        kw["datacenter_pue"] = pue
    # EcoLogits 0.12 does not yet model input tokens; we pass 0 and document it.
    r = text_impacts(m["ecologits_id"], 0, output_tokens, **kw)
    if r.has_errors:
        raise ValueError(f"EcoLogits could not estimate {model_id}: {r.errors}")
    energy = _rng(r.energy.value)
    usage = _rng(r.usage.gwp.value)
    zone = grid_zone or PROVIDER_DEFAULT_ZONE.get(m["ecologits_id"].split("/")[0], "USA")
    gi = grid_mixes().get(zone, {}).get("gwp", 0.0)
    warnings = [w.code for w in (r.warnings or [])]
    if m["hosting"] == "local":
        cost = energy.mid * electricity_usd_per_kwh
        warnings.append("local-model-energy-is-datacenter-proxy-until-measured")
        cost_status = "assumed"
    else:
        cost = api_cost(m, input_tokens, output_tokens)
        cost_status = m["price_status"]
    return CallEstimate(
        model_id=model_id, input_tokens=input_tokens, output_tokens=output_tokens,
        energy_kwh=energy, usage_kgco2e=usage, embodied_kgco2e=_rng(r.embodied.gwp.value),
        water_l=_rng(r.usage.wcf.value), cost_usd=cost, latency_s=None,
        energy_status="modeled", cost_status=cost_status, grid_zone=zone,
        grid_kg_per_kwh=gi, warnings=warnings,
    )


def linear_coefficients(model_id: str) -> dict:
    """Energy/embodied/water as a + b*output_tokens (exact for EcoLogits' formulas).

    Used to ship the estimator to the website without re-implementing EcoLogits.
    """
    e1 = estimate_call(model_id, 0, 1000)
    e2 = estimate_call(model_id, 0, 2000)
    out = {}
    for key in ("energy_kwh", "embodied_kgco2e", "water_l"):
        a1, a2 = getattr(e1, key), getattr(e2, key)
        bl, bh = (a2.low - a1.low) / 1000, (a2.high - a1.high) / 1000
        out[key] = {"a_low": a1.low - 1000 * bl, "b_low": bl, "a_high": a1.high - 1000 * bh, "b_high": bh}
    out["default_zone"] = e1.grid_zone
    out["default_grid_kg_per_kwh"] = e1.grid_kg_per_kwh
    out["warnings"] = sorted(set(e1.warnings))
    return out
