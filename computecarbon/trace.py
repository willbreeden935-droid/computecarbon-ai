"""Trace one AI request: where it likely runs, and a step-by-step energy, carbon
and water calculation with every formula, input and source shown.

Energy follows EcoLogits 0.12 exactly (re-implemented step by step so each
intermediate value can be shown; tests check it matches EcoLogits). Location is
handled as scenarios because providers do not disclose which data center
serves a request:
  verified          you chose the region (Bedrock/Vertex endpoint, your own server)
  provider-reported provider guarantees the country/geo, not the site
  assumed           plausible sites from public reporting or the provider's clouds
"""
from __future__ import annotations

import json
import math
from functools import lru_cache

from .estimator import DATA, model as get_model

# EcoLogits 0.12 constants (ecologits/impacts/llm.py)
GPU_ENERGY_ALPHA = 1.1665273170451914e-06
GPU_ENERGY_BETA = -0.011205921025579175
GPU_ENERGY_GAMMA = 4.052928146734005e-05
LATENCY_ALPHA, LATENCY_BETA, LATENCY_GAMMA = 0.0006785088094353663, 0.0003119310311688259, 0.019473717579473387
GPU_MEMORY_GB, SERVER_GPUS, SERVER_POWER_KW, BATCH = 80, 8, 1.2, 64
GPU_EMB_KG, SERVER_EMB_KG, LIFETIME_S = 273, 5700, 3 * 365 * 24 * 3600


@lru_cache
def locations() -> dict:
    return json.loads((DATA / "locations.json").read_text())


def _arch(model_id: str) -> dict:
    from ecologits.model_repository import models as repo
    m = get_model(model_id)
    prov, name = m["ecologits_id"].split("/", 1)
    prov = {"google": "google_genai"}.get(prov, prov)
    em = repo.find_model(provider=prov, model_name=name)
    p = em.architecture.parameters

    def rng(v):
        return (float(v.min), float(v.max)) if hasattr(v, "min") else (float(v), float(v))
    if hasattr(p, "active"):
        act, tot = rng(p.active), rng(p.total)
    else:
        act = tot = rng(p)
    return {"active": act, "total": tot, "tps": em.deployment.tps if em.deployment else None,
            "ttft": em.deployment.ttft if em.deployment else None, "provider": prov.replace("_genai", ""),
            "warnings": [w.code if hasattr(w, "code") else str(w) for w in (em.warnings or [])]}


def _one(active: float, total: float, tokens: int, a: dict, pue: float, wue: float, grid: float, gwater: float) -> dict:
    mem = 1.2 * total * 16 / 8
    gpus = 2 ** math.ceil(math.log2(math.ceil(mem / GPU_MEMORY_GB)))
    wh_tok = GPU_ENERGY_ALPHA * math.exp(GPU_ENERGY_BETA * BATCH) * active + GPU_ENERGY_GAMMA
    gpu_kwh = tokens * wh_tok / 1000
    if a["tps"]:
        lat = tokens / a["tps"] + (a["ttft"] or 0)
    else:
        lat = tokens * (LATENCY_ALPHA * active + LATENCY_BETA * BATCH + LATENCY_GAMMA)
    server_kwh = (lat / 3600) * SERVER_POWER_KW * (gpus / SERVER_GPUS) / BATCH
    it = server_kwh + gpus * gpu_kwh
    fac = it * pue
    emb = lat * ((gpus / SERVER_GPUS) * SERVER_EMB_KG + gpus * GPU_EMB_KG) / (LIFETIME_S * BATCH)
    return {"memory_gb": mem, "gpus": gpus, "wh_per_token_per_gpu": wh_tok, "gpu_kwh": gpus * gpu_kwh,
            "latency_s": lat, "server_kwh": server_kwh, "it_kwh": it, "facility_kwh": fac,
            "kg_co2e": fac * grid, "water_l": it * (wue + pue * gwater), "embodied_kg": emb}


def trace(model_id: str, output_tokens: int, route_id: str, region: str | None = None) -> dict:
    L = locations()
    route = next(r for r in L["routes"] if r["id"] == route_id)
    a = _arch(model_id)
    infra = L["provider_infra"][a["provider"] if a["provider"] in L["provider_infra"] else "anthropic"]
    if route.get("select"):
        if route["select"] == "gcp":
            locs = [next(g for g in L["gcp"] if g["id"] == "gcp-" + region)]
        elif route["select"] == "aws":
            locs = [L["locations"][next(x["loc"] for x in L["aws"] if x["region"] == region)]]
        else:
            locs = [L["locations"][region]]
        scen = [{"loc": locs[0], "why": "You selected this location", "weight": 1.0, "label": "verified"}]
    else:
        pool = {**L["locations"], **{g["id"]: g for g in L["gcp"]}}
        scen = [{"loc": pool[s["loc"]], "why": s["why"], "source": s.get("source"), "weight": 1 / len(route["scenarios"]),
                 "label": route["certainty"] if len(route["scenarios"]) == 1 else "assumed"} for s in route["scenarios"]]
    rows = []
    for s in scen:
        lo = _one(a["active"][0], a["total"][0], output_tokens, a, infra["pue"][0], infra["wue"][0],
                  s["loc"]["kg_per_kwh"], s["loc"]["water_l_per_kwh"])
        hi = _one(a["active"][1], a["total"][1], output_tokens, a, infra["pue"][1], infra["wue"][1],
                  s["loc"]["kg_per_kwh"], s["loc"]["water_l_per_kwh"])
        rows.append({**s, "low": lo, "high": hi})
    w = lambda k: sum(r["weight"] * (r["low"][k] + r["high"][k]) / 2 for r in rows)
    return {"model_id": model_id, "route": route, "architecture": a, "infra": infra, "scenarios": rows,
            "expected": {k: w(k) for k in ("facility_kwh", "kg_co2e", "water_l", "embodied_kg")},
            "kg_range": (min(r["low"]["kg_co2e"] for r in rows), max(r["high"]["kg_co2e"] for r in rows))}
