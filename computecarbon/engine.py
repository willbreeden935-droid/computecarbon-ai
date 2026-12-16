"""Location-aware task estimate: task spec + model + deployment -> labeled footprint.

Pipeline:
  1. TaskSpec (task_interpreter)      tokens, requests, modality, uncertainty
  2. IT energy per request (EcoLogits 0.12 method, generation phase, before PUE)
  3. Attribution (attribution.py)     evidence level L1-L4, PUE, grid, WUE
  4. calc.footprint                   PUE once, CO2e, onsite vs generation water
  5. x requests (and x expected attempts when a retry rate is given)
  6. "How was this calculated?"       every formula, input and source as text
"""
from __future__ import annotations

from . import attribution, calc
from .calc import Triple
from .estimator import api_cost, model as get_model
from .task_interpreter import TaskSpec
from .trace import _arch, _one


def it_energy_per_request(model_id: str, out_low: int, out_central: int, out_high: int) -> tuple[Triple, Triple, dict]:
    """IT kWh and embodied g CO2e per request.  Low = small end of the parameter range and low tokens."""
    a = _arch(model_id)
    lo = _one(a["active"][0], a["total"][0], max(out_low, 1), a, 1.0, 0, 0, 0)
    hi = _one(a["active"][1], a["total"][1], max(out_high, 1), a, 1.0, 0, 0, 0)
    mid_act = (a["active"][0] + a["active"][1]) / 2
    mid_tot = (a["total"][0] + a["total"][1]) / 2
    mid = _one(mid_act, mid_tot, max(out_central, 1), a, 1.0, 0, 0, 0)
    it = Triple(lo["it_kwh"], mid["it_kwh"], hi["it_kwh"])
    emb = Triple(lo["embodied_kg"] * 1000, mid["embodied_kg"] * 1000, hi["embodied_kg"] * 1000)
    return it, emb, {"architecture": a, "low": lo, "central": mid, "high": hi}


def estimate(spec: TaskSpec, model_id: str, deployment: str = "default-global", *, region: str | None = None,
             zone: str | None = None, cloudtrail_region: str | None = None, retry_rate: float = 0.0) -> dict:
    m = get_model(model_id)
    o = spec.output_tokens
    it1, emb1, detail = it_energy_per_request(model_id, o.low, o.central, o.high)
    att = attribution.attribute(deployment, region=region, zone=zone, cloudtrail_region=cloudtrail_region)
    attempts = 1 + max(0.0, retry_rate)
    n = spec.requests * attempts
    fp = calc.footprint(it1 * n, att["pue"], att["grid"], wue=att.get("wue"),
                        gen_water_l_per_kwh=att.get("gen_water"), embodied_g=emb1 * n)
    i = spec.input_tokens
    cost = None
    if m.get("price_in") is not None and m.get("price_out") is not None:
        cost = Triple(api_cost(m, i.low, o.low) * n, api_cost(m, i.central, o.central) * n, api_cost(m, i.high, o.high) * n)
    a = detail["architecture"]
    p = att["pue"]
    g = att["grid"]
    how = [
        f"Task read as '{spec.category}' ({spec.category_reason}); {spec.requests} request(s) ({spec.requests_reason}).",
        f"Output tokens per request: {o.low}-{o.high} (central {o.central}; {o.basis}). Input tokens: {i.low}-{i.high} ({i.basis}).",
        f"Model size: {a['active'][0]:g}-{a['active'][1]:g} B active parameters (EcoLogits 0.12 estimate, modeled).",
        f"IT energy per request = GPU energy (tokens x Wh/token) + server energy (latency x 1.2 kW x GPU share / batch 64) "
        f"= {calc.convert(it1.low, 'kWh', 'Wh'):.4g}-{calc.convert(it1.high, 'kWh', 'Wh'):.4g} Wh. "
        "Input (prefill) tokens are outside the EcoLogits 0.12 boundary and are not added.",
        f"Facility energy = IT energy x PUE {p.low:g}-{p.high:g} (applied once). Source: {att.get('pue_evidence', {}).get('note', '')}",
        f"CO2e (location-based) = facility energy x grid {g.low:.4g}-{g.high:.4g} kg/kWh "
        f"({'; '.join(sorted({e['source'] for e in att['grid_evidence'] if e.get('source')}))}).",
        f"Onsite water: {fp['onsite_water']['note']}",
        f"Electricity-generation water: {fp['generation_water']['note']}",
        "Embodied hardware emissions are shown separately and are not added to operational CO2e.",
        f"Location evidence: {att['level']} — {att['level_text']}. {att['note']}",
        "Central values use the middle of each input range (model-size midpoint, typical tokens, PUE and grid midpoints); they are not probability-weighted means.",
    ]
    if retry_rate:
        how.insert(2, f"Expected attempts per task = 1 + retry rate {retry_rate:g} (you entered it).")
    return {
        "model": {"id": m["id"], "label": m["label"], "provider": m["provider"]},
        "task": spec.model_dump(),
        "location": {k: v for k, v in att.items() if k not in ("pue", "grid")} | {
            "pue": p.as_dict("ratio"), "grid": g.as_dict("kg CO2e/kWh")},
        "footprint": fp,
        "cost_usd": cost.as_dict("USD") if cost else None,
        "cost_basis": m.get("pricing_basis") or m.get("price_status"),
        "labels": {"energy": "modeled", "pue": att.get("pue_evidence", {}).get("evidence_quality", "assumed"),
                   "grid": "provider-reported (annual average)", "location": att["level"],
                   "cost": m.get("price_status", "provider-reported")},
        "excluded": ["prefill (input-token) energy", "image/video/audio processing", "network transfer",
                     "client device", "model training (not allocated)", "idle and overprovisioned capacity beyond EcoLogits defaults"],
        "how_calculated": how,
    }


RECEIPT_FIELDS = ["receipt_version", "created_at", "model", "provider", "deployment", "evidence_level", "location_status",
                  "regions", "requests", "input_tokens", "output_tokens", "it_energy_wh_low", "it_energy_wh_high",
                  "pue_low", "pue_high", "facility_energy_wh_low", "facility_energy_wh_high",
                  "grid_kg_per_kwh_low", "grid_kg_per_kwh_high", "co2e_g_low", "co2e_g_high",
                  "onsite_water_status", "onsite_water_l_low", "onsite_water_l_high", "water_type",
                  "generation_water_l_low", "generation_water_l_high", "embodied_co2e_g_low", "embodied_co2e_g_high",
                  "cost_usd_low", "cost_usd_high", "energy_label", "request_id", "inference_region", "method"]


def receipt(result: dict, record: dict | None = None) -> dict:
    """Flat environmental receipt (one row) for CSV/PDF export.  No prompt text."""
    from datetime import datetime, timezone
    f, loc, t = result["footprint"], result["location"], result["task"]
    ow, gw = f["onsite_water"], f["generation_water"]
    emb = f.get("embodied_co2e") or {}
    cost = result.get("cost_usd") or {}
    rec = record or {}
    return {
        "receipt_version": "1", "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": result["model"]["id"], "provider": result["model"]["provider"], "deployment": loc["deployment"],
        "evidence_level": loc["level"], "location_status": loc.get("status_text") or loc["level_text"],
        "regions": " | ".join(r.get("region_code") or r.get("grid_zone") for r in loc.get("regions", [])),
        "requests": t["requests"],
        "input_tokens": rec.get("input_tokens") or t["input_tokens"]["central"],
        "output_tokens": rec.get("output_tokens") or t["output_tokens"]["central"],
        "it_energy_wh_low": f["it_energy"]["low"], "it_energy_wh_high": f["it_energy"]["high"],
        "pue_low": loc["pue"]["low"], "pue_high": loc["pue"]["high"],
        "facility_energy_wh_low": f["facility_energy"]["low"], "facility_energy_wh_high": f["facility_energy"]["high"],
        "grid_kg_per_kwh_low": loc["grid"]["low"], "grid_kg_per_kwh_high": loc["grid"]["high"],
        "co2e_g_low": f["co2e_location_based"]["low"], "co2e_g_high": f["co2e_location_based"]["high"],
        "onsite_water_status": ow["status"],
        "onsite_water_l_low": (ow.get("value") or {}).get("low"), "onsite_water_l_high": (ow.get("value") or {}).get("high"),
        "water_type": ow.get("water_type"),
        "generation_water_l_low": (gw.get("value") or {}).get("low"), "generation_water_l_high": (gw.get("value") or {}).get("high"),
        "embodied_co2e_g_low": emb.get("low"), "embodied_co2e_g_high": emb.get("high"),
        "cost_usd_low": cost.get("low"), "cost_usd_high": cost.get("high"),
        "energy_label": "modeled (EcoLogits 0.12 method)",
        "request_id": rec.get("request_id"), "inference_region": rec.get("inference_region"),
        "method": "computecarbon engine v1: facility = IT x PUE; CO2e = facility x grid (location-based); onsite water = IT x WUE",
    }


def receipt_csv(rows: list[dict]) -> str:
    import csv
    import io
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=RECEIPT_FIELDS)
    w.writeheader()
    for r in rows:
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in RECEIPT_FIELDS})
    return buf.getvalue()
