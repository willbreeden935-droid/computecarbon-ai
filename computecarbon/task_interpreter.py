"""Turn a plain-language task into a validated, structured task specification.

The default analyzer is rule-based and runs locally: no prompt text leaves the
machine and the analysis itself uses no AI model (its footprint is reported as
zero model calls).  An optional LLM analyzer could be plugged in later; it would
have to return the same TaskSpec and its own call would be counted.

Token counts:
  * If the user pastes the actual prompt/document text, input tokens are counted
    with tiktoken (o200k_base, the OpenAI GPT-4o+ encoding).  Other vendors'
    tokenizers differ, typically by tens of percent, so the count is labeled
    "counted (o200k_base)", not exact for every model.
  * Otherwise tokens are the category's typical values from catalog.json
    (ASSUMED) with an assumed 0.5x-2x range.
Prompt text is never stored in the TaskSpec; only counts and labels are kept.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field

from .estimator import DATA, catalog

Category = Literal["email", "summarize", "spreadsheet", "research", "finance", "environment", "coding", "math", "rag"]


class TokenRange(BaseModel):
    low: int = Field(ge=0)
    central: int = Field(ge=0)
    high: int = Field(ge=0)
    basis: str


class TaskSpec(BaseModel):
    description_chars: int = Field(ge=0, description="Length of the description; the text itself is not stored")
    category: Category
    category_reason: str
    modality: list[Literal["text", "image", "video", "audio", "document"]]
    input_tokens: TokenRange
    output_tokens: TokenRange
    reasoning_intensity: Literal["low", "medium", "high"]
    document_pages: int | None = None
    images: bool = False
    video: bool = False
    requests: int = Field(1, ge=1)
    requests_reason: str = "one request (default)"
    tool_calls: int = 0
    expected_retries: float = Field(0.0, ge=0)
    capabilities: list[str] = []
    quality: Literal["draft", "standard", "high", "critical"] = "standard"
    latency: Literal["batch", "normal", "interactive"] = "normal"
    uncertainty: list[str] = []
    analyzer: str = "rules-v1 (local, no model call)"
    analyzer_footprint: dict = {"model_calls": 0, "energy_wh": 0.0, "note": "Rule-based analysis runs in your browser or on our server CPU; no AI model is called."}


@lru_cache
def rules() -> dict:
    return json.loads((DATA / "task_rules.json").read_text(encoding="utf-8"))


@lru_cache
def _enc():
    try:
        import tiktoken
        return tiktoken.get_encoding("o200k_base")
    except Exception:  # offline or not installed: fall back to the character heuristic
        return None


def count_tokens(text: str, model_id: str = "gpt-6-2-sol") -> tuple[int, str]:
    """Count with the model's tokenizer when we have it (see tokens.py); otherwise a calibrated estimate."""
    from .tokens import count
    r = count(text, model_id)
    if r["exact"]:
        return r["tokens"], f"{r['label']}: {r['method']}"
    return r["tokens"], f"{r['label']} (range {r['low']}-{r['high']})"


def _typical(cat: str) -> dict:
    return next(t for t in catalog()["task_types"] if t["id"] == cat)


def interpret(task: str, *, prompt_text: str | None = None, document_text: str | None = None,
              requests: int | None = None, quality: str = "standard", latency: str = "normal",
              output_tokens: int | None = None) -> TaskSpec:
    R = rules()
    t = task or ""
    cat, why = "research", "no clear keyword, so a general research request was assumed"
    for cid, pat, reason in R["categories"]:
        if re.search(pat, t, re.I):
            cat, why = cid, reason
            break
    typ = _typical(cat)
    lo, hi = R["low_mult"], R["high_mult"]
    unc = []

    pages = None
    m = re.search(R["pages"], t, re.I)
    if m:
        pages = int(m[1])

    if prompt_text or document_text:
        n, basis = count_tokens((prompt_text or "") + "\n" + (document_text or ""))
        inp = TokenRange(low=n, central=n, high=n, basis=basis)
    elif pages:
        n = pages * R["tokens_per_page"]
        inp = TokenRange(low=int(n * 0.6), central=n, high=int(n * 1.5),
                         basis=f"{pages} pages x {R['tokens_per_page']} tokens/page (assumed; dense pages and tables run higher)")
        unc.append("Document token count estimated from page count.")
    else:
        n = typ["in_tokens"]
        inp = TokenRange(low=int(n * lo), central=n, high=int(n * hi), basis=f"typical for '{typ['label']}' (assumed)")
        unc.append("Input size is a typical value; paste the text for a counted figure.")

    if output_tokens:
        out = TokenRange(low=output_tokens, central=output_tokens, high=output_tokens, basis="you entered it")
    else:
        n = typ["out_tokens"]
        out = TokenRange(low=int(n * lo), central=n, high=int(n * hi), basis=f"typical for '{typ['label']}' (assumed)")
        unc.append("Output length is the largest driver of energy and is a typical value here.")

    reqs, rwhy = 1, "one request (default)"
    if requests:
        reqs, rwhy = requests, "you entered it"
    else:
        for mm in re.finditer(R["count"], t, re.I):
            unit = mm[2].lower()
            unit = unit if unit.endswith("s") else unit + "s"
            if unit in R["per_item_units"]:
                reqs, rwhy = int(mm[1]), f"'{mm[0]}' read as one request per item"
                break

    reasoning = "high" if re.search(R["reasoning_high"], t, re.I) or cat in ("math",) else (
        "medium" if typ["difficulty"] >= 3 else "low")
    img = bool(re.search(R["image"], t, re.I))
    vid = bool(re.search(R["video"], t, re.I))
    aud = bool(re.search(R["audio"], t, re.I))
    modality = ["text"] + (["document"] if pages or document_text or cat in ("summarize", "rag") else []) \
        + (["image"] if img else []) + (["video"] if vid else []) + (["audio"] if aud else [])
    if img or vid or aud:
        unc.append("Image, video and audio processing energy is not modeled yet; only text generation is counted.")
    caps = sorted({*(["code"] if cat == "coding" else []), *(["long-context"] if inp.central > 32000 else []),
                   *(["vision"] if img else []), *(["retrieval"] if cat == "rag" else []),
                   *(["reasoning"] if reasoning == "high" else [])})
    return TaskSpec(description_chars=len(t), category=cat, category_reason=why, modality=modality,
                    input_tokens=inp, output_tokens=out, reasoning_intensity=reasoning, document_pages=pages,
                    images=img, video=vid, requests=reqs, requests_reason=rwhy, capabilities=caps,
                    quality=quality, latency=latency, uncertainty=unc)
