"""Match a model name as an AI gateway or chat app shows it to an energy method.

Institutional gateways (LiteLLM, Open WebUI) use names like ``azure/gpt-4o``,
``gpt-4.1-mini``, ``Llama-3.3-70B-Instruct`` or ``hosted_vllm/mistral-small``.
Order of preference:

1. ComputeCarbon catalog model                      -> EcoLogits, provider PUE included (modeled)
2. EcoLogits model repository (315 models)          -> EcoLogits, provider PUE included (modeled)
3. Parameter count in the name ("70B")             -> EcoLogits method; PUE 1.1-1.8 assumed (modeled)
4. Otherwise                                        -> unavailable (never guessed)

The name tells us nothing verified about *where* a model runs; see ``hosting_hint``.
"""
from __future__ import annotations

import re
from functools import lru_cache

PREFIXES = re.compile(r"^(azure_ai|azure|openai|bedrock|vertex_ai|anthropic|hosted_vllm|vllm|ollama|ollama_chat|"
                      r"together_ai|groq|mistral|mistralai|huggingface|meta-llama|google|gemini|litellm_proxy)/", re.I)
SIZE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[bB](?![a-z])")
ONPREM_PUE = (1.1, 1.8)  # assumed for a university or enterprise server room / data center


def norm(name: str) -> str:
    n = name.strip()
    while PREFIXES.match(n):
        n = PREFIXES.sub("", n, count=1)
    return re.sub(r"[^a-z0-9.]+", "-", n.lower()).strip("-")


@lru_cache
def _ecologits_index() -> list[tuple[str, str, str]]:
    from ecologits.model_repository import models
    out = []
    for m in models.list_models():
        prov = m.provider.value if hasattr(m.provider, "value") else str(m.provider)
        out.append((norm(m.name.split("/")[-1]), prov, m.name))
    return out


_VERSION_SUFFIX = re.compile(r"^-(\d{4}(-\d{2}(-\d{2})?)?|\d{2,}|latest|preview|instruct|chat|v\d+(\.\d+)*)(-.*)?$")


def _is_version_of(n: str, base: str) -> bool:
    """gpt-4o-2024-08-06 is a version of gpt-4o; gpt-4.1-nano is a different model from gpt-4.1."""
    return n.startswith(base + "-") and bool(_VERSION_SUFFIX.match(n[len(base):]))


def resolve(name: str) -> dict:
    from .estimator import catalog
    n = norm(name)
    for m in catalog()["models"]:
        if n in (norm(m["id"]), norm(m["label"])):
            return {"kind": "catalog", "id": m["id"], "label": m["label"], "ecologits_id": m["ecologits_id"], "shown": name}
    idx = _ecologits_index()
    exact = [x for x in idx if x[0] == n]
    if not exact:  # dated or suffixed versions: gpt-4o-2024-08-06 -> gpt-4o
        pref = sorted([x for x in idx if _is_version_of(n, x[0])], key=lambda x: -len(x[0]))
        exact = pref[:1]
    if exact:
        k, prov, full = exact[0]
        return {"kind": "ecologits", "id": f"{prov}/{full}", "label": full, "ecologits_id": f"{prov}/{full}", "shown": name}
    s = SIZE.search(name)
    if s:
        return {"kind": "size", "id": None, "label": name, "params_b": float(s.group(1)), "shown": name}
    return {"kind": "unknown", "id": None, "label": name, "shown": name}


def hosting_hint(name: str, api_base: str | None = None) -> dict:
    """What a gateway's configuration *suggests* about hosting. Configuration, not verified execution."""
    low = (name or "").lower()
    base = (api_base or "").lower()
    if low.startswith(("azure/", "azure_ai/")) or ".openai.azure.com" in base or ".azure.com" in base:
        kind = "cloud: Microsoft Azure"
    elif low.startswith("bedrock/") or "amazonaws.com" in base:
        kind = "cloud: Amazon Bedrock"
    elif low.startswith(("vertex_ai/", "gemini/")) or "googleapis.com" in base:
        kind = "cloud: Google"
    elif low.startswith(("hosted_vllm/", "vllm/", "ollama/", "ollama_chat/")) or re.search(r"(localhost|127\.0\.0\.1|\.duke\.edu|10\.\d+\.\d+\.\d+)", base):
        kind = "self-hosted (gateway points to an inference server it runs)"
    elif low.startswith(("openai/", "anthropic/", "mistral/")):
        kind = "cloud: model provider's own API"
    else:
        kind = "unknown"
    return {"hosting": kind, "evidence": "gateway configuration (model prefix / api_base)" if kind != "unknown" else "none",
            "verified": False,
            "note": "A gateway's configuration says where requests are sent, not which building or region executed them. "
                    "Cloud endpoints can serve from several regions unless the deployment is regional."}


def impacts(name: str, output_tokens: int, input_tokens: int = 0) -> dict:
    """Modeled facility kWh and water (L) per request: low/high, with the method used."""
    r = resolve(name)
    if r["kind"] in ("catalog", "ecologits"):
        from ecologits.estimations import text_impacts
        x = text_impacts(r["ecologits_id"], 0, max(1, output_tokens))
        if x.has_errors:
            return {**r, "status": f"unavailable (EcoLogits: {x.errors})", "kwh": None, "water_l": None}
        e, w = x.energy.value, x.usage.wcf.value
        lo = lambda v: getattr(v, "min", v)  # noqa: E731
        hi = lambda v: getattr(v, "max", v)  # noqa: E731
        return {**r, "status": "modeled (EcoLogits 0.12, provider PUE included)",
                "kwh": {"low": lo(e), "high": hi(e)}, "water_l": {"low": lo(w), "high": hi(w)}}
    if r["kind"] == "size":
        from .trace import _one
        p, a = r["params_b"], {"tps": None, "ttft": None}
        lo = _one(p, p, max(1, output_tokens), a, ONPREM_PUE[0], 0, 0, 0)
        hi = _one(p, p, max(1, output_tokens), a, ONPREM_PUE[1], 0, 0, 0)
        return {**r, "status": f"modeled (EcoLogits method, {p:g}B parameters from the name; PUE {ONPREM_PUE[0]}-{ONPREM_PUE[1]} assumed)",
                "kwh": {"low": lo["facility_kwh"], "high": hi["facility_kwh"]}, "water_l": None}
    return {**r, "status": "unavailable (unknown model; its parameter count is needed)", "kwh": None, "water_l": None}


def coefficients(name: str) -> dict | None:
    """a + b x output_tokens for energy (kWh) and water (L), low/high. Exact for EcoLogits' linear formulas."""
    i1, i2 = impacts(name, 1000), impacts(name, 2000)
    if not i1.get("kwh"):
        return None
    out = {}
    for key in ("kwh", "water_l"):
        if not i1.get(key):
            out[key] = None
            continue
        d = {}
        for side in ("low", "high"):
            b = (i2[key][side] - i1[key][side]) / 1000
            d[f"a_{side}"], d[f"b_{side}"] = i1[key][side] - 1000 * b, b
        out[key] = d
    out["status"] = i1["status"]
    out["label"] = i1["label"]
    return out
