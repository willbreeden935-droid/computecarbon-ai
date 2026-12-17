"""
title: ComputeCarbon environmental receipt
author: ComputeCarbon (github.com/willbreeden935-droid/computecarbon-ai)
version: 0.1.0
license: MIT
description: Shows each answer's estimated electricity, carbon and water (modeled ranges) from the usage Open WebUI reports. No network, no storage.
"""
# Open WebUI Filter Function (https://docs.openwebui.com/reference/plugins/filter/).
# Install: Admin Panel -> Functions -> "+" -> paste this file -> Save -> enable it (globally or per model).
#
# What it does: in `outlet` (after the answer is complete) it reads the model id and the provider-reported
# token usage, computes a modeled footprint and shows it as a status line under the answer ("status" mode)
# and/or appends a one-line receipt to the answer ("append" mode). `inlet` passes requests through unchanged.
#
# Honesty rules: energy is MODELED (EcoLogits method), not measured. The processing location is unknown
# unless an administrator states it in the valves, so carbon is a range. Water is "not available" for
# models without a published water method (self-hosted), never zero. PUE is applied once.

import re
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field

# ---- BEGIN GENERATED DATA (scripts/export_openwebui_filter.py; do not edit by hand) ----
DATA: dict = {
 "version": "2026-12-17",
 "calc_version": "cc-ext-calc-1",
 "prefill_ratio": {
  "low": 0.01,
  "central": 0.0385,
  "high": 0.11
 },
 "grid": {
  "low": 0.03526,
  "high": 0.69929
 },
 "us_grid_kg_per_kwh": 0.3844,
 "nc_grid_kg_per_kwh": 0.28415,
 "models": [
  {
   "match": "gpt-4o",
   "label": "gpt-4o",
   "energy_kwh": {
    "a_low": 7.124999999999753e-06,
    "b_low": 1.4457702201516517e-06,
    "a_high": 7.125000000000187e-06,
    "b_high": 2.4078519237508884e-06
   },
   "water_l": {
    "a_low": 2.5694649999999722e-05,
    "b_low": 5.213832952592229e-06,
    "a_high": 2.5694649999997987e-05,
    "b_high": 8.683356130892039e-06
   }
  },
  {
   "match": "gpt-4o-mini",
   "label": "gpt-4o-mini",
   "energy_kwh": {
    "a_low": 4.3750000000000386e-07,
    "b_low": 6.495220552115724e-08,
    "a_high": 4.3750000000000386e-07,
    "b_high": 7.861813881091914e-08
   },
   "water_l": {
    "a_low": 1.5777416666666686e-06,
    "b_low": 2.3423497369743201e-07,
    "a_high": 1.5777416666666686e-06,
    "b_high": 2.8351797338919067e-07
   }
  },
  {
   "match": "gpt-4.1",
   "label": "gpt-4.1",
   "energy_kwh": {
    "a_low": 1.3624999999999748e-05,
    "b_low": 1.3393797648576904e-06,
    "a_high": 1.3624999999999748e-05,
    "b_high": 2.1156047757161653e-06
   },
   "water_l": {
    "a_low": 4.913538333333259e-05,
    "b_low": 4.830160600014127e-06,
    "a_high": 4.9135383333333456e-05,
    "b_high": 7.629434982506016e-06
   }
  },
  {
   "match": "gpt-4.1-mini",
   "label": "gpt-4.1-mini",
   "energy_kwh": {
    "a_low": 1.4843750000000208e-06,
    "b_low": 1.7457893621689552e-07,
    "a_high": 2.96875000000015e-06,
    "b_high": 5.459473118063621e-07
   },
   "water_l": {
    "a_low": 5.3530520833335645e-06,
    "b_low": 6.295781983811162e-07,
    "a_high": 1.0706104166667563e-05,
    "b_high": 1.9688315923235564e-06
   }
  },
  {
   "match": "mistral-small-latest",
   "label": "mistral-small-latest",
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 3.447233269386098e-07,
    "a_high": 0.0,
    "b_high": 3.447233269386098e-07
   },
   "water_l": {
    "a_low": 0.0,
    "b_low": 2.1059445217961513e-06,
    "a_high": 0.0,
    "b_high": 2.1059445217961513e-06
   }
  },
  {
   "match": "mistral-medium-latest",
   "label": "mistral-medium-latest",
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 6.356113597390543e-07,
    "a_high": 0.0,
    "b_high": 8.701984829652193e-07
   },
   "water_l": {
    "a_low": 0.0,
    "b_low": 3.8830045907286184e-06,
    "a_high": 0.0,
    "b_high": 5.316117549545125e-06
   }
  },
  {
   "match": "mistral-large-latest",
   "label": "mistral-large-latest",
   "energy_kwh": {
    "a_low": 3.238333333333357e-05,
    "b_low": 3.0774085986025716e-06,
    "a_high": 3.238333333333357e-05,
    "b_high": 3.0774085986025716e-06
   },
   "water_l": {
    "a_low": 0.00019783257500000095,
    "b_low": 1.880015442270782e-05,
    "a_high": 0.00019783257500000095,
    "b_high": 1.880015442270782e-05
   }
  }
 ],
 "size_table": [
  {
   "params_b": 0.5,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 7.338120351296414e-08,
    "a_high": 0.0,
    "b_high": 1.2007833302121403e-07
   }
  },
  {
   "params_b": 1,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 7.393733677923307e-08,
    "a_high": 0.0,
    "b_high": 1.2098836927510864e-07
   }
  },
  {
   "params_b": 3,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 7.616186984430874e-08,
    "a_high": 0.0,
    "b_high": 1.2462851429068702e-07
   }
  },
  {
   "params_b": 8,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 8.172320250699802e-08,
    "a_high": 0.0,
    "b_high": 1.337288768296331e-07
   }
  },
  {
   "params_b": 14,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 8.839680170222512e-08,
    "a_high": 0.0,
    "b_high": 1.4464931187636838e-07
   }
  },
  {
   "params_b": 32,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 1.0841759928790643e-07,
    "a_high": 0.0,
    "b_high": 1.7741061701657417e-07
   }
  },
  {
   "params_b": 70,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 6.027349100973791e-07,
    "a_high": 0.0,
    "b_high": 9.862934892502567e-07
   }
  },
  {
   "params_b": 123,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 8.385354149954035e-07,
    "a_high": 0.0,
    "b_high": 1.3721488609015693e-06
   }
  },
  {
   "params_b": 405,
   "energy_kwh": {
    "a_low": 0.0,
    "b_low": 8.3726882547924e-06,
    "a_high": 0.0,
    "b_high": 1.3700762598751199e-05
   }
  }
 ]
}
# ---- END GENERATED DATA ----

_PREFIX = re.compile(r"^(azure_ai|azure|openai|bedrock|vertex_ai|anthropic|hosted_vllm|vllm|ollama|ollama_chat|together_ai|groq|"
                     r"mistral|mistralai|huggingface|meta-llama|google|gemini|litellm_proxy)/", re.I)
_VERSION = re.compile(r"^-(\d{4}(-\d{2}(-\d{2})?)?|\d{2,}|latest|preview|instruct|chat|v\d+(\.\d+)*)(-.*)?$")
_SIZE = re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[bB](?![a-z])")


def norm(name: str) -> str:
    n = (name or "").strip()
    while _PREFIX.match(n):
        n = _PREFIX.sub("", n, count=1)
    return re.sub(r"[^a-z0-9.]+", "-", n.lower()).strip("-")


def _lin(c: dict, side: str, tokens: float) -> float:
    return c[f"a_{side}"] + c[f"b_{side}"] * tokens


def _size_coef(p: float) -> dict:
    t = DATA["size_table"]
    if p <= t[0]["params_b"]:
        return t[0]["energy_kwh"]
    for a, b in zip(t, t[1:]):
        if p <= b["params_b"]:
            f = (p - a["params_b"]) / (b["params_b"] - a["params_b"])
            return {k: a["energy_kwh"][k] + f * (b["energy_kwh"][k] - a["energy_kwh"][k]) for k in a["energy_kwh"]}
    return t[-1]["energy_kwh"]


def method_for(model: str, params_b: float | None = None) -> dict:
    """Energy method for a model id: known model > parameter count > unknown."""
    n = norm(model)
    for m in sorted(DATA["models"], key=lambda m: -len(m["match"])):
        if n == m["match"] or (n.startswith(m["match"] + "-") and _VERSION.match(n[len(m["match"]):])):
            return {"kind": "known", "energy": m["energy_kwh"], "water": m["water_l"], "label": m["label"]}
    s = _SIZE.search(model or "")
    p = params_b or (float(s.group(1)) if s else None)
    if p:
        return {"kind": "size", "energy": _size_coef(p), "water": None, "label": f"{p:g}B parameters"}
    return {"kind": "unknown", "energy": None, "water": None, "label": None}


def estimate(model: str, input_tokens: int, output_tokens: int, *, params_b: float | None = None,
             grid_kg_per_kwh: float | None = None, tokens_label: str = "provider-reported") -> dict:
    """Modeled footprint of one answer. Ranges low/central/high; every value labeled."""
    m = method_for(model, params_b)
    base = {"model": model, "method": m["kind"], "tokens": {"input": input_tokens, "output": output_tokens, "label": tokens_label}}
    if not m["energy"]:
        return {**base, "energy_wh": None, "co2e_g": None, "water_ml": None,
                "note": "Energy not available: the model is not recognised and its parameter count is unknown "
                        "(set it in this filter's valves)."}
    pr = DATA["prefill_ratio"]
    e = m["energy"]
    lo = _lin(e, "low", output_tokens + pr["low"] * input_tokens)
    hi = _lin(e, "high", output_tokens + pr["high"] * input_tokens)
    mid = (_lin(e, "low", output_tokens + pr["central"] * input_tokens) + _lin(e, "high", output_tokens + pr["central"] * input_tokens)) / 2
    g = DATA["grid"]
    if grid_kg_per_kwh:  # administrator-stated grid: a single value, labeled as stated by the admin
        co2 = {"low": lo * grid_kg_per_kwh * 1000, "central": mid * grid_kg_per_kwh * 1000, "high": hi * grid_kg_per_kwh * 1000}
        grid_note = f"grid {grid_kg_per_kwh} kg/kWh set by the administrator"
    else:
        central = DATA["nc_grid_kg_per_kwh"] if m["kind"] == "size" else DATA["us_grid_kg_per_kwh"]
        co2 = {"low": lo * g["low"] * 1000, "central": mid * central * 1000, "high": hi * g["high"] * 1000}
        grid_note = "location unknown, so a wide grid range (assumed)"
    w = None
    if m["water"]:
        wc = m["water"]
        w = {"low": _lin(wc, "low", output_tokens + pr["low"] * input_tokens) * 1000,
             "central": (_lin(wc, "low", output_tokens + pr["central"] * input_tokens)
                         + _lin(wc, "high", output_tokens + pr["central"] * input_tokens)) / 2 * 1000,
             "high": _lin(wc, "high", output_tokens + pr["high"] * input_tokens) * 1000}
    return {**base, "energy_wh": {"low": lo * 1000, "central": mid * 1000, "high": hi * 1000}, "co2e_g": co2, "water_ml": w,
            "labels": {"energy": "modeled", "co2e": "modeled", "water": "modeled" if w else "unavailable"},
            "note": ("EcoLogits method for " + (m["label"] or model) + ("; PUE 1.1-1.8 assumed" if m["kind"] == "size" else "; provider PUE included"))
                    + f"; {grid_note}."}


def _fmt(v: float, unit: str) -> str:
    def sig(x):
        return f"{x:.0f}" if x >= 100 else f"{x:.1f}" if x >= 10 else f"{x:.2f}" if x >= 1 else f"{x:.2g}"
    if unit == "Wh":
        return f"{sig(v / 1000)} kWh" if v >= 1000 else f"{sig(v * 1000)} mWh" if v < 1 else f"{sig(v)} Wh"
    if unit == "g":
        return f"{sig(v / 1000)} kg" if v >= 1000 else f"{sig(v * 1000)} mg" if v < 1 else f"{sig(v)} g"
    return f"{sig(v / 1000)} L" if v >= 1000 else f"{sig(v)} mL"


def receipt_text(r: dict, short: bool = False) -> str:
    if not r.get("energy_wh"):
        return "ComputeCarbon: footprint not available for this model (unknown size)."
    e, c, w = r["energy_wh"], r["co2e_g"], r["water_ml"]
    water = f"water {_fmt(w['low'], 'mL')}–{_fmt(w['high'], 'mL')}" if w else "water not available"
    tok = r["tokens"]
    if short:  # fits Open WebUI's one-line status
        return f"⚡ ~{_fmt(e['central'], 'Wh')} · CO₂e {_fmt(c['low'], 'g')}–{_fmt(c['high'], 'g')} · {water} · modeled, location unknown"
    return (f"⚡ ~{_fmt(e['central'], 'Wh')} (range {_fmt(e['low'], 'Wh')}–{_fmt(e['high'], 'Wh')}) · "
            f"CO₂e {_fmt(c['low'], 'g')}–{_fmt(c['high'], 'g')} · {water} · "
            f"{tok['input']}+{tok['output']} tokens ({tok['label']}) · modeled estimate, location unknown")


def _usage(msg: dict) -> dict | None:
    u = msg.get("usage") or (msg.get("info") or {}).get("usage")
    if not isinstance(u, dict):
        return None
    it = u.get("prompt_tokens", u.get("input_tokens"))
    ot = u.get("completion_tokens", u.get("output_tokens"))
    return {"input": int(it), "output": int(ot)} if it is not None and ot is not None else None


class Filter:
    class Valves(BaseModel):
        priority: int = Field(default=0, description="Filter order (lower runs first).")
        mode: str = Field(default="status", description="status = line under the answer; append = add a receipt line to "
                                                        "the answer text; both.")
        grid_kg_per_kwh: Optional[float] = Field(default=None, description="Only if you KNOW the grid of the data center "
                                                                           "that runs these models (kg CO2e/kWh). Leave empty otherwise.")
        model_params_b: str = Field(default="", description="Optional 'model-id=70, other-id=8' parameter counts (billions) "
                                                            "for self-hosted models whose names do not include the size.")

    class UserValves(BaseModel):
        show_receipt: bool = Field(default=True, description="Show the environmental receipt after each answer.")

    def __init__(self):
        self.valves = self.Valves()

    def _params(self, model: str) -> float | None:
        for part in (self.valves.model_params_b or "").split(","):
            if "=" in part:
                k, v = part.split("=", 1)
                if norm(k) == norm(model):
                    try:
                        return float(v)
                    except ValueError:
                        return None
        return None

    def inlet(self, body: dict, __user__: Optional[dict] = None) -> dict:
        return body  # nothing is read, changed or stored on the way in

    async def outlet(self, body: dict, __user__: Optional[dict] = None,
                     __event_emitter__: Optional[Callable[[Any], Any]] = None) -> dict:
        uv = (__user__ or {}).get("valves")
        if uv is not None and not getattr(uv, "show_receipt", True):
            return body
        msgs = body.get("messages") or []
        last = next((m for m in reversed(msgs) if m.get("role") == "assistant"), None)
        if not last:
            return body
        model = body.get("model") or ""
        u = _usage(last)
        if u:
            r = estimate(model, u["input"], u["output"], params_b=self._params(model), grid_kg_per_kwh=self.valves.grid_kg_per_kwh)
        else:  # no usage reported: visible characters / 4 (modeled), input unknown -> 0 visible
            out = max(1, len(last.get("content") or "") // 4)
            inp = sum(len(m.get("content") or "") for m in msgs[:-1]) // 4
            r = estimate(model, inp, out, params_b=self._params(model), grid_kg_per_kwh=self.valves.grid_kg_per_kwh,
                         tokens_label="modeled from visible text")
        text = receipt_text(r)
        if self.valves.mode in ("status", "both") and __event_emitter__:
            await __event_emitter__({"type": "status", "data": {"description": receipt_text(r, short=True), "done": True}})
        if self.valves.mode in ("append", "both"):
            last["content"] = (last.get("content") or "") + f"\n\n---\n<sub>{text}</sub>"
        return body
