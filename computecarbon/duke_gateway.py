"""Duke AI Gateway connector (Duke's LiteLLM proxy, OpenAI-compatible).

Duke issues personal API keys at https://dashboard.ai.duke.edu/api-keys; requests go to
https://litellm.oit.duke.edu/v1. This module:

  * lists the models the gateway offers            GET /v1/models          (no charge)
  * reads the gateway's model configuration         GET /model/info         (no charge; may be admin-only)
  * reads the key's spend and budget                GET /key/info           (no charge; may be restricted)
  * compares models' modeled footprints             no request at all
  * sends a chat request and returns a receipt      POST /v1/chat/completions  (CAN COST MONEY)

Safety rules built in:
  * The key is read from the DUKE_AI_GATEWAY_KEY environment variable on the backend. It is never
    returned, logged, written to disk or sent anywhere except the gateway.
  * chat() refuses to run unless charges were explicitly allowed (allow_charges=True or
    COMPUTECARBON_ALLOW_CHARGES=1). Duke's gateway bills per token against the user's allowance.
  * Receipts hold token counts, timings and gateway headers only, never the prompt or the answer.
  * A model name or LiteLLM's api_base header says where the gateway SENDS a request. It is
    configuration, not verified evidence of the building or region that executed it.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from . import model_match

DEFAULT_BASE = "https://litellm.oit.duke.edu/v1"
KEY_ENV = "DUKE_AI_GATEWAY_KEY"
BASE_ENV = "DUKE_AI_GATEWAY_BASE"
ALLOW_ENV = "COMPUTECARBON_ALLOW_CHARGES"
PREFILL = {"low": 0.01, "central": 0.0385, "high": 0.11}  # input-token energy as a share of output-token energy
GRID = {"low": 0.03526, "high": 0.69929}  # kg CO2e/kWh sensitivity range (processing location not disclosed)
NC_GRID = 0.284  # EPA eGRID 2023 North Carolina average: assumed central value for Duke-hosted models only
US_GRID = 0.3844
LITELLM_HEADERS = ("x-litellm-response-cost", "x-litellm-model-api-base", "x-litellm-model-id", "x-litellm-model-group",
                   "x-litellm-response-duration-ms", "x-litellm-key-spend", "x-litellm-version")


class ChargesNotAllowed(RuntimeError):
    """Raised before any billable request when charges have not been explicitly allowed."""


class NoKey(RuntimeError):
    pass


@dataclass
class DukeGateway:
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    allow_charges: bool | None = None
    transport: httpx.BaseTransport | None = field(default=None, repr=False)  # tests inject a mock transport
    timeout: float = 60.0

    def __post_init__(self):
        self.api_key = self.api_key or os.environ.get(KEY_ENV) or None
        self.base_url = (self.base_url or os.environ.get(BASE_ENV) or DEFAULT_BASE).rstrip("/")
        if self.allow_charges is None:
            self.allow_charges = os.environ.get(ALLOW_ENV) == "1"

    # ---- plumbing -------------------------------------------------------------------------
    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _client(self) -> httpx.Client:
        if not self.api_key:
            raise NoKey(f"No Duke AI Gateway key. Create one at https://dashboard.ai.duke.edu/api-keys and set {KEY_ENV} "
                        "in the backend environment (never in browser code or a public repository).")
        return httpx.Client(headers={"Authorization": f"Bearer {self.api_key}"}, timeout=self.timeout, transport=self.transport)

    @property
    def _root(self) -> str:  # LiteLLM management routes live at the proxy root, not under /v1
        return self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url

    def _get_optional(self, url: str) -> tuple[Any | None, str]:
        with self._client() as c:
            r = c.get(url)
        if r.status_code in (401, 403):
            return None, f"not permitted for this key (HTTP {r.status_code})"
        if r.status_code == 404:
            return None, "endpoint not offered by this gateway (HTTP 404)"
        r.raise_for_status()
        return r.json(), "ok"

    # ---- free calls -----------------------------------------------------------------------
    def list_models(self) -> list[dict]:
        """Models the gateway offers to this key, each with the energy method we can apply."""
        with self._client() as c:
            r = c.get(f"{self.base_url}/models")
        r.raise_for_status()
        out = []
        for m in r.json().get("data", []):
            mid = m.get("id", "")
            res = model_match.resolve(mid)
            out.append({"id": mid, "owned_by": m.get("owned_by"), "energy_method": res["kind"],
                        "matched_to": res.get("label") if res["kind"] in ("catalog", "ecologits") else None,
                        "params_b": res.get("params_b"), "hosting_hint": model_match.hosting_hint(mid)})
        return out

    def model_info(self) -> dict:
        """LiteLLM's model configuration (deployment names, api_base). Often admin-only; secrets are dropped."""
        data, status = self._get_optional(f"{self._root}/model/info")
        if data is None:
            return {"status": status, "models": []}
        rows = []
        for d in data.get("data", []):
            lp = d.get("litellm_params") or {}
            rows.append({"model_name": d.get("model_name"), "deployment": lp.get("model"),
                         "hosting_hint": model_match.hosting_hint(lp.get("model") or d.get("model_name") or "", lp.get("api_base")),
                         "max_tokens": (d.get("model_info") or {}).get("max_tokens")})
        return {"status": status, "models": rows}

    def key_info(self) -> dict:
        """Spend and budget for this key, when the gateway allows a key to read its own info."""
        data, status = self._get_optional(f"{self._root}/key/info")
        if data is None:
            return {"status": status}
        info = data.get("info", data)
        return {"status": status, "spend_usd": info.get("spend"), "max_budget_usd": info.get("max_budget"),
                "budget_duration": info.get("budget_duration"), "models": info.get("models")}

    # ---- billable -------------------------------------------------------------------------
    def chat(self, model: str, messages: list[dict], *, max_tokens: int = 512, **params) -> dict:
        """Send one chat request. Returns {'answer': text, 'receipt': {...}}. The receipt never holds text."""
        if not self.allow_charges:
            raise ChargesNotAllowed("This request is billed by the Duke AI Gateway. Set allow_charges=True or "
                                    f"{ALLOW_ENV}=1 only after the account owner has approved the spend.")
        body = {"model": model, "messages": messages, "max_tokens": max_tokens, "stream": False, **params}
        t0 = time.perf_counter()
        with self._client() as c:
            r = c.post(f"{self.base_url}/chat/completions", json=body)
        latency = time.perf_counter() - t0
        r.raise_for_status()
        j = r.json()
        usage = j.get("usage") or {}
        answer = ((j.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        headers = {h: r.headers[h] for h in LITELLM_HEADERS if h in r.headers}
        return {"answer": answer, "receipt": receipt(model, usage, latency_s=latency, headers=headers,
                                                     served_model=j.get("model"))}

    # ---- no request -----------------------------------------------------------------------
    def compare(self, models: list[str] | None = None, *, input_tokens: int = 800, output_tokens: int = 400) -> list[dict]:
        """Modeled footprint of one typical request on each model. Uses list_models() only if no list is given."""
        names = models if models is not None else [m["id"] for m in self.list_models()]
        rows = [estimate(n, input_tokens, output_tokens) for n in names]
        return sorted(rows, key=lambda x: (x["energy_wh"] is None, (x["energy_wh"] or {}).get("central", 0)))


def _hosting_kind(model: str, api_base: str | None) -> str:
    h = model_match.hosting_hint(model, api_base)["hosting"]
    return "self" if h.startswith("self-hosted") else "cloud" if h.startswith("cloud") else "unknown"


def _grid_name(g: float) -> str:
    return "North Carolina eGRID 2023, assumed for Duke-hosted" if g == NC_GRID else "US average, assumed"


def estimate(model: str, input_tokens: int, output_tokens: int, api_base: str | None = None) -> dict:
    """Modeled energy / carbon / water for one request. Input tokens add a prefill share (measured on M1, 1-11%)."""
    lo = model_match.impacts(model, output_tokens + round(PREFILL["low"] * input_tokens))
    hi = model_match.impacts(model, output_tokens + round(PREFILL["high"] * input_tokens))
    mid = model_match.impacts(model, output_tokens + round(PREFILL["central"] * input_tokens))
    hint = model_match.hosting_hint(model, api_base)
    base = {"model": model, "method": mid["status"], "hosting_hint": hint, "location_level": 5,
            "location": "Unknown processing location (Duke has not published where each model runs)"}
    if not mid.get("kwh"):
        return {**base, "energy_wh": None, "co2e_g": None, "water_ml": None,
                "labels": {"energy": "unavailable", "co2e": "unavailable", "water": "unavailable"}}
    e = {"low": lo["kwh"]["low"] * 1000, "central": (mid["kwh"]["low"] + mid["kwh"]["high"]) / 2 * 1000, "high": hi["kwh"]["high"] * 1000}
    central_grid = NC_GRID if _hosting_kind(model, api_base) == "self" or mid["kind"] == "size" else US_GRID
    co2 = {"low": e["low"] * GRID["low"], "central": e["central"] * central_grid, "high": e["high"] * GRID["high"]}
    w = None
    if mid.get("water_l"):
        w = {"low": lo["water_l"]["low"] * 1000, "central": (mid["water_l"]["low"] + mid["water_l"]["high"]) / 2 * 1000,
             "high": hi["water_l"]["high"] * 1000}
    return {**base, "energy_wh": e, "co2e_g": co2, "water_ml": w,
            "grid_note": f"Carbon range uses {GRID['low']}-{GRID['high']} kg/kWh because the location is unknown; central "
                         f"{central_grid} kg/kWh ({_grid_name(central_grid)}).",
            "labels": {"energy": "modeled", "co2e": "modeled", "water": "modeled" if w else "unavailable", "grid": "assumed"}}


def receipt(model: str, usage: dict, *, latency_s: float | None = None, headers: dict | None = None, served_model: str | None = None) -> dict:
    """Environmental receipt from provider-reported usage. No prompt or answer text."""
    headers = headers or {}
    it = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
    ot = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
    det = usage.get("completion_tokens_details") or {}
    est = estimate(served_model or model, it, ot, headers.get("x-litellm-model-api-base"))
    cost = headers.get("x-litellm-response-cost")
    return {
        "model_requested": model, "model_served": served_model,
        "tokens": {"input": it, "output": ot, "reasoning": det.get("reasoning_tokens"),
                   "cached_input": (usage.get("prompt_tokens_details") or {}).get("cached_tokens"), "label": "provider-reported"},
        "latency_s": round(latency_s, 3) if latency_s is not None else None,
        "gateway_cost_usd": float(cost) if cost not in (None, "", "None") else None,
        "gateway_headers": {k: v for k, v in headers.items() if k != "x-litellm-key-spend"},
        **{k: est[k] for k in ("energy_wh", "co2e_g", "water_ml", "labels", "method", "hosting_hint", "location_level", "location")},
        "grid_note": est.get("grid_note"),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse
    import json
    ap = argparse.ArgumentParser(prog="python -m computecarbon.duke_gateway", description="Duke AI Gateway: models and footprints (no charges)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("models", help="list models the gateway offers to your key (free)")
    sub.add_parser("info", help="gateway model configuration and key budget, if permitted (free)")
    cp = sub.add_parser("compare", help="modeled footprint of a typical request on each model (free)")
    cp.add_argument("--input", type=int, default=800)
    cp.add_argument("--output", type=int, default=400)
    cp.add_argument("models", nargs="*", help="model names; default: every model the gateway lists")
    a = ap.parse_args(argv)
    g = DukeGateway()
    if a.cmd == "compare" and a.models:
        out: Any = g.compare(a.models, input_tokens=a.input, output_tokens=a.output)
    elif not g.configured:
        print(f"Set {KEY_ENV} first (key from https://dashboard.ai.duke.edu/api-keys).")
        return 2
    elif a.cmd == "models":
        out = g.list_models()
    elif a.cmd == "info":
        out = {"model_info": g.model_info(), "key_info": g.key_info()}
    else:
        out = g.compare(input_tokens=a.input, output_tokens=a.output)
    print(json.dumps(out, indent=1, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
