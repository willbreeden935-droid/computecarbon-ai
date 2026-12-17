# Methodology

## 1. Unit of analysis
Resources per **successfully completed business task** = all model calls, retries, escalations, tool calls and retrievals that share one task ID (see `tracking.py`), divided by successful completions.

## 2. Energy
**API (proprietary) models — modeled.** EcoLogits 0.12 (`ecologits.estimations.text_impacts`):
- GPU energy per output token = α·e^(β·batch)·P_active + γ (fitted on ML.ENERGY data), batch = 64.
- Server (non-GPU) energy = latency × server power share; latency from observed tokens/s and time-to-first-token where EcoLogits has them.
- Facility energy = IT energy × PUE (provider defaults: Anthropic 1.09–1.14, OpenAI 1.20, Google 1.09, Mistral 1.16).
- Closed models have **ranges** of active parameters → min/max energy. We show both.
- Limitation: input tokens and prompt caching are not yet modeled by EcoLogits, so long-input tasks are under-estimated.

**Local (self-hosted) models — measured when benchmarked.** `benchmarks/run_benchmark.py` wraps each run in a CodeCarbon tracker (time-integrated power, 1 s sampling). Boundary: device-level (CPU+GPU+RAM), **not** facility-level; idle power is included in the window, so we recommend also measuring a no-load baseline and subtracting it. On Mac, `sudo` is needed for powermetrics; otherwise results are labeled *modeled*. Until measured, the website shows the EcoLogits datacenter figure as a labeled proxy.

## 3. Carbon
- Operational, location-based: kg CO2e = facility kWh × annual-average grid factor (EcoLogits mix table; default USA 0.384 kg/kWh for US providers).
- PUE applied once (inside energy). No separate cooling term → no double counting.
- Embodied (GPU + server manufacturing, amortized over 3 years by usage time) reported **separately**.
- Water: EcoLogits WCF = IT energy × (on-site WUE + PUE × grid water intensity).
- Marginal/consequential analysis is **not** performed: requires WattTime/Electricity Maps. Region comparisons use annual averages and are labeled "executable only if you control the region".

## 4. Cost
API: tokens × provider-listed price (standard tier). Local: kWh × $0.15/kWh (assumed; replace with your tariff). Hardware capex is not included.

## 5. Probability of success
Preferred: measured success rate per (model, task type) from `benchmarks/results.json`, graded objectively (numeric tolerance, regex, required-content, executed unit tests). No model grades its own output.
Fallback prior (assumed): p = 1 / (1 + e^(−1.6·(tier − difficulty − 0.5·q + 0.5))), where tier = provider positioning 1–5, difficulty = 1–5 per task type, q = 0/1/2 for basic/standard/high quality.

## 6. Routing (multi-objective, quality-constrained)
For each allowed model m with fallback f (the most capable allowed model):
- E[cost] = cost_m + (1 − p_m)·cost_f; same for kWh, kg CO2e and seconds.
- Hard constraints: approved providers, local-only (data security), final success ≥ 0.9, first-try p ≥ 0.5, max cost, max time.
- Score = w_cost·norm(E[cost]) + w_carbon·norm(E[kg]) + w_time·norm(E[s]); weights from the user's priority. Lowest score wins.
- Explanation lists the pick, p and its source, expected cost/energy/CO2e with range, savings vs the largest model, runner-ups, and invalidating conditions.

## 7. Evaluation design (to run)
Compare largest-model, cheapest-model, rule-based, quality-constrained (and later ML) routing on the benchmark suite with ≥3 repeated trials, fixed prompts, temperature 0, and documented hardware. Metrics: energy, CO2e, cost and latency per successful task; accuracy; retry rate; routing regret (vs oracle best model per task). Current strategy figures on the website are **modeled** with assumed priors, not experimental results.

## 8. Request tracing: location, step-by-step math (`trace.py`, website "Trace")
**Location certainty labels.** *verified*: you chose the region (Amazon Bedrock or Vertex AI endpoint, or your own hardware). *provider-reported*: the provider guarantees the country or geography (Anthropic `inference_geo: "us"`; OpenAI data residency with in-region processing: US, EU, Japan, Australia, India) but not the site. *assumed*: plausible sites from public reporting (AWS Project Rainier in Indiana; OpenAI Stargate in Abilene, Texas) or the provider's cloud regions. No provider discloses which data center served a given request, so assumed scenarios get equal weights and results are shown as a range.

**Grid and water factors per site.** US states: EPA eGRID2023 state CO2e output rate (via CodeCarbon). Google Cloud regions: Google's published region intensity. Other countries: EcoLogits country mixes. Grid water intensity is country-level (US states use the US value).

**Steps** (identical to EcoLogits 0.12; a test checks `trace.py` reproduces EcoLogits' energy exactly):
1. tokens T (output only)
2. memory = 1.2 × total params × 2 bytes; GPUs = next power of 2 ≥ memory / 80 GB
3. GPU Wh/token = 1.1665e-6 · e^(−0.0112·64) · active params + 4.053e-5; GPU kWh = T × that × GPUs / 1000
4. latency = T / tokens-per-second + time-to-first-token; server kWh = latency/3600 × 1.2 kW × GPUs/8 / 64
5. facility kWh = (server + GPU) × PUE
6. CO2e = facility kWh × site grid factor
7. water = IT kWh × (on-site WUE + PUE × grid water intensity)
8. embodied = latency × (GPUs/8 × 5,700 + GPUs × 273 kg) / (3 years × 64)

Cross-check: Google's disclosed median Gemini Apps text prompt (May 2025): 0.24 Wh, 0.03 g CO2e, 0.26 mL, full boundary with PUE 1.09.

## Location-aware engine (v1, 2026-12-16)
Code: `computecarbon/engine.py`, `calc.py` (Pint units), `attribution.py`, `infra.py`, `task_interpreter.py`; the website runs the same formulas in the browser from precomputed data.

1. **Task → TaskSpec** (Pydantic). Rule-based categories, counts ("50 emails" → 50 requests), pages × 500 tokens, typical tokens with an assumed 0.5x–2x range. No AI model reads your task; prompt text is never stored.
2. **IT energy per request** = GPU energy (output tokens × Wh/token from the EcoLogits 0.12 regression) + server energy (latency × 1.2 kW × GPU share ÷ batch 64). This is the EcoLogits method *before* PUE. Prefill is excluded (outside the EcoLogits boundary).
3. **Facility energy = IT energy × PUE.** PUE is applied exactly once; `calc.facility_energy` refuses energy that already includes PUE.
4. **CO2e (location-based) = facility kWh × grid kg CO2e/kWh.** Market-based needs a documented factor; certificates are not netted to zero.
5. **Onsite water = IT kWh × WUE**, only when the WUE is per IT kWh (both AWS and Microsoft define it that way); water type (withdrawal vs cooling/humidification) is kept. N/A → "not applicable"; missing → "unknown"; never zero.
6. **Generation water = facility kWh × electricity-mix water factor** (EcoLogits), separate from onsite water.
7. **Embodied CO2e** separate, never added to operational.
8. **Uncertainty**: every value is low / central / high. Low uses the small end of the parameter range, low tokens and low PUE/grid; high the opposite; central uses the middle of each input. No probability weights are invented.

### Evidence levels
| Level | Meaning | Example | Inputs used |
|---|---|---|---|
| L1 verified | Region recorded for this request | Bedrock + CloudTrail `inferenceRegion` | That Region's AWS PUE/WUE (CY2025) and grid |
| L2 region-constrained | Pinned by configuration or contract | Bedrock in-Region, Vertex/Azure regional, Claude `inference_geo=us`, Mistral EU, DeepSeek (China per privacy policy) | Region or country grid; operator PUE |
| L3 documented candidates | One of several Regions | Bedrock us./eu./global. profiles before CloudTrail | Min–max across candidates |
| L4 unknown | Not disclosed | Default provider APIs | Min–max across all grids in our table, world average central; hyperscaler PUE range (assumed) |

PUE/WUE lookup order: exact Region → provider geography → provider global, and the scope used is printed.

## Phase 4 additions (2026-12-17)
- **Prefill vs decode.** EcoLogits 0.12 scales with output tokens only. We add prefill as ratio × decode energy per token × input tokens; CPU measurements give a prefill:decode per-token time ratio of 0.10–0.11. Apple Silicon runs split energy by Ollama's prompt_eval and eval windows.
- **PUE once.** Facility estimates (EcoLogits, provider disclosures) already include PUE; local measurements are IT-only. PUE is never applied to a number that already includes it.
- **Emission-factor types.** Every factor is tagged production or consumption based, average or marginal, operational or lifecycle (table on the Method page).
- **Uncertainty.** `computecarbon/uncertainty.py` samples each input over its documented range (n=5000, seed 2026) and reports p5/p50/p95 and Spearman sensitivity.
- **Held-out evaluation.** Routing is trained and scored on disjoint task sets (`benchmarks/split_experiment.py`).
