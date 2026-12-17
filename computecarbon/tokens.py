"""Token counting with the best tokenizer available, and an honest label for each count.

Order of preference for a piece of text and a model:
  1. provider-reported  - counts returned by the provider or local server after a real call
                          (always preferred; use `reported()` to wrap them)
  2. counted (exact)    - the model's own tokenizer run locally:
                          * OpenAI: tiktoken o200k_base / cl100k_base
                          * open-weight models: the GGUF file's vocabulary via llama.cpp, or a
                            Hugging Face `tokenizer.json` via the `tokenizers` library
  3. counted (proxy)    - a related public tokenizer (Gemma's for Gemini, which Google says share
                          a vocabulary family). Close, not exact.
  4. estimated          - characters / (characters per token measured for that tokenizer family on
                          our business-text corpus, data/token_calibration.json), with a p10-p90 range.
                          Claude, Mistral and DeepSeek have no tokenizer we can run here, so their
                          ratio is the spread across all measured tokenizers and is labeled assumed.

Input, output, cached and reasoning tokens are kept separate in `TokenUsage`.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"
TOKENIZER_DIR = Path(os.environ.get("COMPUTECARBON_TOKENIZERS", DATA / "tokenizers"))

# catalog provider / local family -> tokenizer family
FAMILY = {"OpenAI": "o200k_base", "Anthropic": None, "Google": "gemma3", "Mistral": None, "DeepSeek": None,
          "Self-hosted (open weights)": None}
LOCAL_FAMILY = {"qwen": "qwen3", "llama": "llama3", "gemma": "gemma3", "smollm": "smollm2", "ministral": None, "mistral": None}
GGUF_PATHS: dict[str, str] = {}   # family -> path to any GGUF of that family (set by callers / env)


@lru_cache
def calibration() -> dict:
    return json.loads((DATA / "token_calibration.json").read_text())


def family_for(model_id: str, provider: str | None = None) -> str | None:
    if provider is None:
        try:
            from .estimator import catalog
            provider = next((m["provider"] for m in catalog()["models"] if m["id"] == model_id), None)
        except Exception:
            provider = None
    if provider in FAMILY and FAMILY[provider]:
        return FAMILY[provider]
    low = model_id.lower()
    if low.startswith(("gpt", "o1", "o3", "o4", "openai/")):
        return "o200k_base"
    for k, fam in LOCAL_FAMILY.items():
        if k in low:
            return fam
    return None


@lru_cache
def _tiktoken(name: str):
    try:
        import tiktoken
        return tiktoken.get_encoding(name)
    except Exception:  # not installed, or the encoding file cannot be downloaded (offline)
        return None


@lru_cache
def _hf(family: str):
    p = TOKENIZER_DIR / f"{family}.json"
    if not p.exists():
        return None
    try:
        from tokenizers import Tokenizer
        return Tokenizer.from_file(str(p))
    except Exception:
        return None


@lru_cache
def _gguf(family: str):
    path = GGUF_PATHS.get(family) or os.environ.get(f"COMPUTECARBON_GGUF_{family.upper()}")
    if not path or not Path(path).exists():
        return None
    try:
        from llama_cpp import Llama
        return Llama(model_path=path, vocab_only=True, verbose=False)
    except Exception:
        return None


def count(text: str, model_id: str, provider: str | None = None) -> dict:
    """Tokens in `text` for `model_id`, with method and label. Never silently pretends to be exact."""
    fam = family_for(model_id, provider)
    exact_label = "counted (model's own tokenizer)"
    if provider == "Google" or (fam == "gemma3" and "gemini" in model_id.lower()):
        exact_label = "counted (proxy: Gemma tokenizer; Gemini's own count is provider-reported only)"
    if fam in ("o200k_base", "cl100k_base"):
        enc = _tiktoken(fam)
        if enc:
            n = len(enc.encode(text))
            return {"tokens": n, "low": n, "high": n, "method": f"tiktoken {fam}", "label": exact_label, "exact": True}
    if fam:
        tok = _hf(fam)
        if tok:
            n = len(tok.encode(text, add_special_tokens=False).ids)
            return {"tokens": n, "low": n, "high": n, "method": f"Hugging Face tokenizers ({fam})", "label": exact_label, "exact": True}
        g = _gguf(fam)
        if g:
            n = len(g.tokenize(text.encode(), add_bos=False))
            return {"tokens": n, "low": n, "high": n, "method": f"llama.cpp GGUF vocabulary ({fam})", "label": exact_label, "exact": True}
    cal = calibration()["tokenizers"]
    if fam and fam in cal:
        c = cal[fam]
        label = f"estimated (characters / {c['ratio']:.2f}, measured for {fam})"
    else:
        rs = [v["ratio"] for v in cal.values()]
        c = {"ratio": sum(rs) / len(rs), "p10": min(v["p10"] for v in cal.values()), "p90": max(v["p90"] for v in cal.values())}
        label = "estimated (no public tokenizer for this model; ratio is the spread of measured tokenizers, assumed)"
    n = len(text)
    return {"tokens": max(1, round(n / c["ratio"])) if n else 0, "low": round(n / c["p90"]), "high": round(n / c["p10"]),
            "method": "calibrated character ratio", "label": label, "exact": False}


@dataclass
class TokenUsage:
    """One request's tokens, each with its source. None means unknown, never zero."""
    input: int | None = None
    output: int | None = None
    cached_input: int | None = None
    reasoning: int | None = None
    source: str = "estimated"
    notes: list[str] = field(default_factory=list)

    @classmethod
    def from_provider(cls, usage: dict) -> "TokenUsage":
        """Normalize OpenAI / Anthropic / Gemini / Ollama usage blocks."""
        u = usage or {}
        inp = u.get("input_tokens", u.get("prompt_tokens", u.get("promptTokenCount", u.get("prompt_eval_count"))))
        out = u.get("output_tokens", u.get("completion_tokens", u.get("candidatesTokenCount", u.get("eval_count"))))
        cached = (u.get("cache_read_input_tokens") or (u.get("prompt_tokens_details") or {}).get("cached_tokens")
                  or u.get("cachedContentTokenCount"))
        reasoning = ((u.get("completion_tokens_details") or {}).get("reasoning_tokens") or u.get("thoughtsTokenCount")
                     or (u.get("output_tokens_details") or {}).get("reasoning_tokens"))
        return cls(inp, out, cached, reasoning, "provider-reported")

    def to_dict(self) -> dict:
        return asdict(self)


def completed_task_tokens(attempts: list[TokenUsage]) -> dict:
    """All attempts of one task, failed ones included: what the completed task really used."""
    def tot(k):
        vals = [getattr(a, k) for a in attempts]
        return None if any(v is None for v in vals) else sum(vals)
    return {"attempts": len(attempts), "input": tot("input"), "output": tot("output"),
            "cached_input": tot("cached_input"), "reasoning": tot("reasoning"),
            "sources": sorted({a.source for a in attempts})}
