"""Optional metadata sources for the model registry: OpenRouter and Hugging Face Hub.

Both are public and need no key for read access. They are kept SEPARATE from the curated
catalog: OpenRouter prices are a reseller's listed prices (not the provider's direct price),
and Hugging Face model cards are self-reported by the uploader. Every record keeps its source,
retrieval time and label so the website never mixes them up with official provider pricing.

Usage (on a normal computer; the build sandbox can't reach these hosts):
    python -m computecarbon.registry_sources --openrouter --hf google/gemma-3-1b-it Qwen/Qwen3-1.7B
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import urllib.request
from pathlib import Path

OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"
HF_MODEL = "https://huggingface.co/api/models/{repo}"
OUT = Path(__file__).resolve().parent / "data" / "external_registry.json"


def _get(url: str, timeout: float = 30) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "computecarbon-registry/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def normalize_openrouter(payload: dict, retrieved: str | None = None) -> list[dict]:
    """OpenRouter lists prices in USD per token as strings; convert to USD per million tokens."""
    out = []
    for m in payload.get("data", []):
        p = m.get("pricing") or {}

        def per_m(k):
            try:
                v = float(p.get(k))
            except (TypeError, ValueError):
                return None
            return round(v * 1e6, 6) if v >= 0 else None  # OpenRouter uses -1 for "variable"
        arch = m.get("architecture") or {}
        out.append({"source": "openrouter", "label": "reseller-listed (OpenRouter), not direct provider price",
                    "id": m.get("id"), "name": m.get("name"), "created": m.get("created"),
                    "context_window": m.get("context_length"),
                    "input_modalities": arch.get("input_modalities"), "output_modalities": arch.get("output_modalities"),
                    "price_in_per_m": per_m("prompt"), "price_out_per_m": per_m("completion"),
                    "cached_in_per_m": per_m("input_cache_read"), "reasoning_price_per_m": per_m("internal_reasoning"),
                    "hugging_face_id": m.get("hugging_face_id") or None, "retrieved": retrieved or _now(), "url": OPENROUTER_MODELS})
    return out


def normalize_hf(payload: dict, retrieved: str | None = None) -> dict:
    """Keep only what the Hub reports; parameter counts come from safetensors metadata when present."""
    st = payload.get("safetensors") or {}
    card = payload.get("cardData") or {}
    return {"source": "huggingface", "label": "self-reported by uploader (Hugging Face Hub)",
            "id": payload.get("id") or payload.get("modelId"), "pipeline_tag": payload.get("pipeline_tag"),
            "license": card.get("license"), "params": st.get("total"), "library": payload.get("library_name"),
            "created": payload.get("createdAt"), "last_modified": payload.get("lastModified"),
            "downloads": payload.get("downloads"), "base_model": card.get("base_model"),
            "retrieved": retrieved or _now(), "url": HF_MODEL.format(repo=payload.get("id", ""))}


def match_catalog(records: list[dict], catalog_models: list[dict]) -> dict[str, dict]:
    """Best-effort link of OpenRouter ids (provider/model) to catalog ids, for side-by-side display only."""
    def key(s):
        return "".join(ch for ch in s.lower() if ch.isalnum())
    by = {key(r["id"].split("/", 1)[-1]): r for r in records if r.get("id")}
    out = {}
    for m in catalog_models:
        r = by.get(key(m["id"]))
        if r:
            out[m["id"]] = r
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--openrouter", action="store_true")
    ap.add_argument("--hf", nargs="*", default=[])
    a = ap.parse_args(argv)
    res = {"retrieved": _now(), "openrouter": [], "huggingface": []}
    if a.openrouter:
        res["openrouter"] = normalize_openrouter(_get(OPENROUTER_MODELS))
    for repo in a.hf:
        res["huggingface"].append(normalize_hf(_get(HF_MODEL.format(repo=repo))))
    OUT.write_text(json.dumps(res, indent=1))
    print(f"Wrote {OUT}: {len(res['openrouter'])} OpenRouter models, {len(res['huggingface'])} Hugging Face models")


if __name__ == "__main__":
    main()
