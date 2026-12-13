"""Multi-provider AI gateway built on LiteLLM.

What it adds on top of LiteLLM:
  * one request format for every provider (OpenAI-style messages)
  * per-call token, reasoning-token, latency, retry and cost tracking
  * pricing from ComputeCarbon's verified catalog first, LiteLLM's price map second
  * optional fallback chain (try the next model when a call fails)
  * a hard spending limit checked BEFORE each call, using the worst-case cost
  * modeled energy and emissions per call through EcoLogits (when the model is in the catalog)
  * simulation mode (LiteLLM mock responses), so routing can be tested with no API key and no charges
  * optional task-level logging through tracking.Tracker (no prompt text stored)

Nothing here sends a request unless you call complete() without simulate=True and with your own key.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .estimator import catalog, estimate_call

# LiteLLM model strings for catalog ids. Edit when providers publish new API names.
LITELLM_NAMES = {
    "claude-haiku-5-5": "anthropic/claude-haiku-5-5",
    "claude-sonnet-5-5": "anthropic/claude-sonnet-5-5",
    "claude-opus-5-5": "anthropic/claude-opus-5-5",
    "gpt-6-luna": "openai/gpt-6-luna",
    "gpt-6-2-sol": "openai/gpt-6.2-sol",
    "gpt-6-2-astra": "openai/gpt-6.2-astra",
    "gemini-3-5-flash-lite": "gemini/gemini-3.5-flash-lite",
    "gemini-3-6-flash": "gemini/gemini-3.6-flash",
    "gemini-4-carbon": "gemini/gemini-4-carbon",
}
_BY_LITELLM = {v: k for k, v in LITELLM_NAMES.items()}


TRANSIENT = {"RateLimitError", "Timeout", "APIConnectionError", "ServiceUnavailableError",
             "InternalServerError", "APIError"}


class SpendLimitExceeded(RuntimeError):
    pass


@dataclass
class GatewayResult:
    model: str
    catalog_id: str | None
    model_version: str
    text: str
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int | None
    seconds: float
    retries: int
    cost_usd: float | None
    price_source: str
    kwh: float | None
    kg_co2e: float | None
    energy_label: str
    simulated: bool
    errors: list[str] = field(default_factory=list)


def _catalog_model(model: str) -> dict | None:
    cid = _BY_LITELLM.get(model, model)
    return next((m for m in catalog()["models"] if m["id"] == cid), None)


def price(model: str, input_tokens: int, output_tokens: int, response=None) -> tuple[float | None, str]:
    m = _catalog_model(model)
    if m and m.get("price_in") is not None:
        return (input_tokens * m["price_in"] + output_tokens * m["price_out"]) / 1e6, f"catalog ({m['price_status']})"
    try:
        import litellm
        if response is not None:
            return float(litellm.completion_cost(completion_response=response)), "litellm price map"
        pi, po = litellm.cost_per_token(model=model, prompt_tokens=input_tokens, completion_tokens=output_tokens)
        return float(pi + po), "litellm price map"
    except Exception:
        return None, "unavailable"


class Gateway:
    def __init__(self, spend_limit_usd: float | None = None, max_retries: int = 2, fallbacks: list[str] | None = None,
                 tracker=None, timeout: float = 120):
        self.spend_limit_usd = spend_limit_usd
        self.spent_usd = 0.0
        self.max_retries = max_retries
        self.fallbacks = fallbacks or []
        self.tracker = tracker
        self.timeout = timeout
        self.log: list[GatewayResult] = []

    def _guard(self, model: str, messages: list[dict], max_tokens: int):
        if self.spend_limit_usd is None:
            return
        rough_in = sum(len(str(m.get("content", ""))) for m in messages) // 3 + 50  # generous token estimate
        worst, _ = price(model, rough_in, max_tokens)
        if worst is None:
            raise SpendLimitExceeded(f"No price known for {model}; refusing to call it while a spending limit is set.")
        if self.spent_usd + worst > self.spend_limit_usd:
            raise SpendLimitExceeded(f"Call could cost up to ${worst:.4f}; ${self.spent_usd:.4f} of ${self.spend_limit_usd:.2f} already spent.")

    def complete(self, model: str, messages: list[dict], max_tokens: int = 512, temperature: float | None = None,
                 simulate: bool = False, mock_text: str = "Simulated reply.", task_id: str | None = None, **kw) -> GatewayResult:
        import litellm
        litellm.drop_params = True  # drop settings a model rejects (e.g. temperature on some reasoning models)
        chain = [model] + [f for f in self.fallbacks if f != model]
        errors: list[str] = []
        retries = 0
        for mdl in chain:
            self._guard(mdl, messages, max_tokens)
            for attempt in range(self.max_retries + 1):
                t0 = time.perf_counter()
                try:
                    extra = {"mock_response": mock_text} if simulate else {}
                    if temperature is not None:
                        extra["temperature"] = temperature
                    r = litellm.completion(model=mdl, messages=messages, max_tokens=max_tokens,
                                           timeout=self.timeout, **extra, **kw)
                except Exception as e:  # network, auth, rate limit, provider outage
                    errors.append(f"{mdl}: {type(e).__name__}: {str(e)[:160]}")
                    retries += 1
                    transient = type(e).__name__ in TRANSIENT
                    if not transient:
                        break  # auth errors, bad parameters, unknown model: go to the next fallback
                    if attempt < self.max_retries:
                        time.sleep(min(8, 2 ** attempt))
                    continue
                sec = time.perf_counter() - t0
                u = r.usage
                itok, otok = int(u.prompt_tokens or 0), int(u.completion_tokens or 0)
                det = getattr(u, "completion_tokens_details", None)
                rtok = getattr(det, "reasoning_tokens", None) if det else None
                cost, src = price(mdl, itok, otok, r)
                if cost is not None and not simulate:
                    self.spent_usd += cost
                cid = _BY_LITELLM.get(mdl) if _catalog_model(mdl) else None
                kwh = kg = None
                label = "unavailable (model not in EcoLogits catalog)"
                if cid:
                    est = estimate_call(cid, itok, otok + (rtok or 0))
                    kwh, kg, label = est.energy_kwh.mid, est.usage_kgco2e.mid, "modeled (EcoLogits, midpoint of range)"
                res = GatewayResult(model=mdl, catalog_id=cid, model_version=str(getattr(r, "model", mdl)),
                                    text=r.choices[0].message.content or "", input_tokens=itok, output_tokens=otok,
                                    reasoning_tokens=rtok, seconds=sec, retries=retries, cost_usd=cost, price_source=src,
                                    kwh=kwh, kg_co2e=kg, energy_label=label, simulated=simulate, errors=errors)
                self.log.append(res)
                if self.tracker and task_id:
                    self.tracker.record_call(task_id, cid or mdl, input_tokens=itok, output_tokens=otok,
                                             seconds=sec, is_retry=retries > 0, reasoning_tokens=rtok or 0,
                                             cost_usd=None if simulate else cost)
                return res
        raise RuntimeError("All models in the chain failed: " + " | ".join(errors))

    def summary(self) -> dict:
        n = len(self.log)
        return {"calls": n, "spent_usd": round(self.spent_usd, 6), "limit_usd": self.spend_limit_usd,
                "retries": sum(r.retries for r in self.log),
                "input_tokens": sum(r.input_tokens for r in self.log), "output_tokens": sum(r.output_tokens for r in self.log),
                "kwh_modeled": sum(r.kwh or 0 for r in self.log), "simulated_calls": sum(r.simulated for r in self.log)}
