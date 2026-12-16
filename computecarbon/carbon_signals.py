"""Live grid carbon signals: Electricity Maps (average) and WattTime (marginal).

Average vs marginal, kept apart on purpose:
  * Electricity Maps `carbon-intensity` = AVERAGE intensity of the electricity consumed
    in a zone (gCO2e/kWh, lifecycle by default). Good for reporting a footprint.
  * WattTime `co2_moer` = MARGINAL operating emissions rate: the emissions of the
    generator that responds to one more kWh of load. Good for deciding WHEN/WHERE to
    run flexible work. Free accounts get the full MOER only for CAISO_NORTH and a
    0-100 percentile (`signal-index`) everywhere else.

Shifting is only offered when the caller says the workload is controllable (a batch
job, a self-hosted model, a cloud region you choose). A request to a proprietary API
whose processing site you cannot choose is NOT controllable, and we say so instead of
suggesting a "greener time" that would change nothing.

Keys live only in server environment variables:
  ELECTRICITYMAPS_API_KEY       (header `auth-token`)
  WATTTIME_USERNAME / WATTTIME_PASSWORD   (basic auth -> bearer token)
Without them every function raises SignalUnavailable; nothing is invented.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.parse
import urllib.request
from collections.abc import Callable

EM_BASE = "https://api.electricitymap.org/v3"
WT_BASE = "https://api.watttime.org"
Fetch = Callable[[str, dict], dict]


class SignalUnavailable(RuntimeError):
    pass


def _http(url: str, headers: dict) -> dict:
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 (fixed https hosts)
        return json.loads(r.read().decode())


def electricity_maps_latest(zone: str, *, fetch: Fetch = _http, key: str | None = None) -> dict:
    """Average carbon intensity right now for an Electricity Maps zone (e.g. 'US-CAL-CISO')."""
    key = key or os.environ.get("ELECTRICITYMAPS_API_KEY")
    if not key:
        raise SignalUnavailable("ELECTRICITYMAPS_API_KEY is not set on the server.")
    url = f"{EM_BASE}/carbon-intensity/latest?{urllib.parse.urlencode({'zone': zone})}"
    try:
        d = fetch(url, {"auth-token": key})
    except Exception as e:  # network, 401, 429 ...
        raise SignalUnavailable(f"Electricity Maps request failed: {e}") from e
    if d.get("carbonIntensity") is None:
        raise SignalUnavailable(f"Electricity Maps returned no value for {zone}.")
    return {"zone": d.get("zone", zone), "value": d["carbonIntensity"], "unit": "gCO2e/kWh",
            "datetime": d.get("datetime"), "kind": "average",
            "label": "provider-reported (Electricity Maps, average, " +
                     ("estimated" if d.get("isEstimated") else "measured grid data") + ")",
            "emission_factor_type": d.get("emissionFactorType", "lifecycle"), "source": "Electricity Maps API v3"}


def _wt_token(fetch: Fetch, user: str, pw: str) -> str:
    auth = base64.b64encode(f"{user}:{pw}".encode()).decode()
    try:
        return fetch(f"{WT_BASE}/login", {"Authorization": f"Basic {auth}"})["token"]
    except Exception as e:
        raise SignalUnavailable(f"WattTime login failed: {e}") from e


def watttime_marginal(region: str, *, fetch: Fetch = _http, user: str | None = None, pw: str | None = None) -> dict:
    """Marginal signal for a WattTime region (e.g. 'CAISO_NORTH', 'PJM_DC').

    Tries the full MOER first; if the plan does not allow it, falls back to the
    0-100 percentile index and labels it as such (a percentile is not an emission factor)."""
    user = user or os.environ.get("WATTTIME_USERNAME")
    pw = pw or os.environ.get("WATTTIME_PASSWORD")
    if not (user and pw):
        raise SignalUnavailable("WATTTIME_USERNAME / WATTTIME_PASSWORD are not set on the server.")
    hdr = {"Authorization": f"Bearer {_wt_token(fetch, user, pw)}"}
    q = urllib.parse.urlencode({"region": region, "signal_type": "co2_moer"})
    try:
        d = fetch(f"{WT_BASE}/v3/forecast?{q}&horizon_hours=0", hdr)
        pt = d["data"][0]
        unit = (d.get("meta") or {}).get("units", "lbs_co2_per_mwh")
        val = pt["value"] * (0.453592 if unit == "lbs_co2_per_mwh" else 1.0)  # lb/MWh -> g/kWh
        return {"region": region, "value": round(val, 1), "unit": "gCO2/kWh", "datetime": pt.get("point_time"),
                "kind": "marginal", "label": "provider-reported (WattTime MOER, marginal)", "source": "WattTime API v3"}
    except SignalUnavailable:
        raise
    except Exception:
        pass
    try:
        d = fetch(f"{WT_BASE}/v3/signal-index?{q}", hdr)
        pt = d["data"][0]
    except Exception as e:
        raise SignalUnavailable(f"WattTime request failed: {e}") from e
    return {"region": region, "percentile": pt["value"], "unit": "percentile (0 = cleanest, 100 = dirtiest)",
            "datetime": pt.get("point_time"), "kind": "marginal-index",
            "label": "provider-reported (WattTime percentile; not an emission factor)", "source": "WattTime API v3"}


def advise(*, controllable: bool, kind_of_work: str, average: dict | None = None, marginal: dict | None = None) -> dict:
    """Should the user move this work in time or place? Only if they actually can."""
    if not controllable:
        return {"shift": False, "reason": (
            "This work runs wherever the AI provider sends it, so changing the time or your own location "
            "would not change which power plants supply it. Use the average factor for reporting only.")}
    out = {"shift": None, "kind_of_work": kind_of_work}
    if marginal and "percentile" in marginal:
        p = marginal["percentile"]
        out.update(shift=p >= 60, reason=f"The grid is at the {p}th percentile of its recent marginal emissions; "
                   + ("waiting for a lower percentile would likely cut emissions." if p >= 60 else "now is a relatively clean time."))
    elif marginal and "value" in marginal:
        out.update(shift=None, reason=f"Marginal rate now is {marginal['value']} gCO2/kWh. Compare with the forecast before delaying.")
    elif average:
        out.update(shift=None, reason="Only the average factor is available; it describes the mix, not the effect of moving load. "
                                      "Add a WattTime key to decide on shifting.")
    else:
        out.update(shift=None, reason="No live grid signal is configured on the server.")
    return out
