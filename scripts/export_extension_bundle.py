"""Build the versioned public data bundle used by the ComputeCarbon browser extension.

Writes:
  extension/src/data/bundle.json   packaged with the extension (works offline)
  docs/bundle/v1.json              same file on GitHub Pages; the extension may fetch it
                                   to pick up refreshed numbers without a new release
  docs/bundle/manifest.json        {schema, version, generated, sha256}

The bundle holds numbers and sources only: model energy/water coefficients
(EcoLogits 0.12 method, provider PUE/WUE already included), token calibration,
grid sensitivity range, task rules and the location-evidence hierarchy.
No user data is involved.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = 1

web = json.loads((ROOT / "web" / "data.json").read_text())
rules = json.loads((ROOT / "computecarbon" / "data" / "task_rules.json").read_text())
tokcal = json.loads((ROOT / "computecarbon" / "data" / "token_calibration.json").read_text())

import sys  # noqa: E402

sys.path.insert(0, str(ROOT))
from computecarbon import attribution  # noqa: E402

unk = attribution.attribute("default-global")
grid = unk["grid"]

models = []
for m in web["models"]:
    if m.get("hosting") != "api":
        continue
    c = m["coef"]
    models.append({
        "id": m["id"], "label": m["label"], "provider": m["provider"], "tier": m.get("capability_tier"),
        "reasoning": m.get("reasoning"),
        "energy_kwh": c["energy_kwh"], "water_l": c["water_l"], "embodied_kg": c["embodied_kgco2e"],
        "home_grid_kg_per_kwh": c["default_grid_kg_per_kwh"], "home_zone": c["default_zone"],
        "warnings": c.get("warnings", []),
    })

# Phrases each site shows for its models, mapped to catalog ids. Matching is by
# normalized substring; anything unmatched falls back to the platform default,
# which is labeled "assumed".
aliases = {
    "OpenAI": [["astra", "gpt-6-2-astra"], ["6.2-sol", "gpt-6-2-sol"], ["6-2-sol", "gpt-6-2-sol"], ["sol", "gpt-6-2-sol"],
               ["luna", "gpt-6-luna"], ["mini", "gpt-6-luna"]],
    "Anthropic": [["opus", "claude-opus-5-5"], ["sonnet", "claude-sonnet-5-5"], ["haiku", "claude-haiku-5-5"]],
}

bundle = {
    "schema": SCHEMA,
    "version": dt.date.today().isoformat(),
    "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "calc_version": "cc-ext-calc-1",
    "about": "ComputeCarbon public data bundle. Energy and water coefficients follow EcoLogits 0.12 "
             "(energy per request = a + b x output tokens, facility level, provider PUE included; water = "
             "onsite cooling + electricity generation, consumption). Values are modeled estimates, not measurements.",
    "sources": {
        "energy": "https://ecologits.ai/latest/methodology/llm_inference/",
        "token_calibration": "computecarbon/data/token_calibration.json (measured 2026-12-17)",
        "grid": "EPA eGRID 2023, Ember 2025, EIA-930 (see DATA_SOURCES.md)",
        "prefill": "Measured: Apple M1 chip power, 800 runs, 2.4-4.4% of decode energy per token; CPU timing 10-11%",
    },
    "models": models,
    "aliases": aliases,
    "platform_defaults": {
        "chatgpt": {"provider": "OpenAI", "model": "gpt-6-2-sol",
                    "note": "ChatGPT did not show which model answered; assumed its standard model."},
        "claude": {"provider": "Anthropic", "model": "claude-sonnet-5-5",
                   "note": "Claude did not show which model answered; assumed its default model."},
    },
    "prefill_ratio": {"low": 0.01, "central": 0.0385, "high": 0.11,
                      "basis": "Energy to read one input token relative to writing one output token. Central = measured "
                               "Apple M1 pooled value; range spans GPU-class (assumed) to CPU timing (measured)."},
    "hidden_input_tokens": {"low": 0, "high": 3000,
                            "basis": "System prompts, memory and tool instructions are sent with every message but are not "
                                     "shown. Size not disclosed; 0-3,000 tokens assumed."},
    "hidden_reasoning": {"multiplier_high": 4.0,
                         "basis": "Thinking/reasoning modes can write tokens that are not shown. When the page shows that "
                                  "thinking was used, the high end allows up to 4x the visible answer (assumed)."},
    "grid": {"low": grid.low, "high": grid.high,
             "basis": "Processing location not disclosed, so carbon is a sensitivity range across the grids in our "
                      "region table; the central value uses the provider's home-country average (EcoLogits default)."},
    "location_levels": {
        "1": "Verified execution facility",
        "2": "Verified execution region",
        "3": "Contractually constrained region or geography",
        "4": "Documented possible processing regions",
        "5": "Unknown processing location",
    },
    "platform_location": {
        "chatgpt": {"level": 5, "note": "OpenAI does not say where a ChatGPT conversation is processed. Data-residency "
                    "options exist for some business plans, but a browser cannot see which applies."},
        "claude": {"level": 5, "note": "Anthropic does not say where a claude.ai conversation is processed. It uses "
                   "several cloud providers; a browser cannot see which one served a message."},
    },
    "tokens": {k: {"ratio": v["ratio"], "p10": v["p10"], "p90": v["p90"]} for k, v in tokcal["tokenizers"].items()},
    "token_family": {"OpenAI": "o200k_base", "Anthropic": "o200k_base"},
    "token_note": {"OpenAI": "Counted with OpenAI's o200k tokenizer on the visible text.",
                   "Anthropic": "Anthropic's tokenizer is not public; estimated from visible text with a measured "
                                "characters-per-token ratio (range p10-p90)."},
    "task_rules": rules["categories"],
}

# ---- DukeGPT (Open WebUI on Duke's LiteLLM gateway). Duke has not published which models it runs or
# where; these are common model names, matched only if the page shows one of them.
from computecarbon import model_match  # noqa: E402

DUKE_CANDIDATES = ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano", "o1", "o3-mini", "o4-mini",
                   "mistral-small-latest", "mistral-medium-latest", "mistral-large-latest",
                   "Meta-Llama-3.1-8B-Instruct", "Meta-Llama-3.1-70B-Instruct", "Meta-Llama-3.1-405B-Instruct"]
duke_models = []
for name in DUKE_CANDIDATES:
    c = model_match.coefficients(name)
    if c and c.get("kwh"):
        duke_models.append({"match": model_match.norm(name), "label": c["label"], "energy_kwh": c["kwh"], "water_l": c["water_l"],
                            "method": c["status"]})
size_table = []
for p in (0.5, 1, 3, 8, 14, 32, 70, 123, 405):
    c = model_match.coefficients(f"model {p}B")
    size_table.append({"params_b": p, "energy_kwh": c["kwh"]})
eg = json.loads((ROOT / "computecarbon" / "data" / "grid" / "egrid_states.json").read_text())
bundle["duke"] = {
    "models": duke_models,
    "size_table": size_table,
    "size_method": "EcoLogits method from the parameter count in the model name; PUE 1.1-1.8 assumed (on-premises or unknown host).",
    "nc_grid_kg_per_kwh": eg["states"]["NC"]["kg_co2e_per_kwh"],
    "nc_grid_source": "EPA eGRID 2023, North Carolina state average (used only as the assumed central value for self-hosted models)",
    "us_grid_kg_per_kwh": 0.3844,
    "facts": "Duke OIT describes DukeGPT as combining on-premises open-source models with cloud-based models through Duke's "
             "AI Gateway (LiteLLM). Which model runs where, the cloud regions, hardware and energy data are not published.",
}
bundle["platform_defaults"]["dukegpt"] = {"provider": "Duke", "model": None,
                                          "note": "DukeGPT did not show which model answered."}
bundle["platform_location"]["dukegpt"] = {"level": 5, "note": "Duke has not published where each DukeGPT model runs. Some "
                                          "models run on Duke's own servers and others in the cloud; a browser cannot tell which. "
                                          "Duke OIT could verify this (see the DukeGPT pilot proposal)."}
bundle["token_note"]["Duke"] = "Provider-reported by DukeGPT when it shows usage for the answer; otherwise estimated from visible text."
bundle["token_family"]["Duke"] = "o200k_base"

from computecarbon import clean_energy  # noqa: E402

bundle["equiv"] = clean_energy.EQUIV
bundle["equiv_source"] = clean_energy.EPA_SOURCE
text = json.dumps(bundle, indent=1)
for p in (ROOT / "extension" / "src" / "data" / "bundle.json", ROOT / "docs" / "bundle" / "v1.json"):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
(ROOT / "docs" / "bundle" / "manifest.json").write_text(json.dumps({
    "schema": SCHEMA, "version": bundle["version"], "generated": bundle["generated"], "url": "v1.json",
    "sha256": hashlib.sha256(text.encode()).hexdigest()}, indent=1))
print("bundle", bundle["version"], len(models), "models", len(text) // 1024, "KB")
