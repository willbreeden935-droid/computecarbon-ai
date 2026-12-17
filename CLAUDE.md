# CLAUDE.md — ComputeCarbon AI

Guidance for any AI assistant (or person) working on this repository.

## Mission
Answer: *What is the least resource-intensive way to successfully complete a particular business task without compromising its required quality?* The unit of analysis is the **successfully completed business task**, not the prompt or token.

## Seven-pillar research framework (keep every change tied to one or more)
1. **Underutilized information** – combine model-size estimates (EcoLogits), hardware/latency data, API prices, data-center PUE/WUE and grid intensity (EcoLogits mixes, Google Cloud region data via CodeCarbon) into one task-level view.
2. **Corporate demand** – enterprises track AI *spend* (FinOps) but rarely tie it to task success or emissions. Test willingness to pay with the interview guide in COMPETITIVE_ANALYSIS.md.
3. **Artificial intelligence** – predict resources per task and route to the model that satisfies quality constraints at the lowest expected cost/carbon/time, including escalation on failure.
4. **Product development** – Python package + FastAPI API + single-file website; runs on a MacBook, no GPU needed.
5. **Autonomous intelligence** – `computecarbon/monitor.py` checks model releases, price staleness, scheduled price changes and grid datasets, and writes an audit log.
6. **Competitive advantage** – completed-task accounting + quality-constrained routing + environmental intelligence + savings in one tool. Prior art exists (see COMPETITIVE_ANALYSIS.md); do not claim originality for components.
7. **Financial and environmental value** – savings calculator and strategy comparison quantify $, kWh, kg CO2e and failed-output reductions.

## Non-negotiable rules
- Never fabricate measurements, benchmarks, quality scores, savings, data connections or emissions.
- Label every number: `measured`, `provider-reported`, `modeled`, `assumed`, `unavailable`.
- API-model energy is **modeled** (EcoLogits) with ranges; never claim to measure ChatGPT/Claude/Gemini electricity.
- Apply PUE once (EcoLogits already does). Report embodied emissions separately from operational.
- Do not assign an API request to a specific data center or utility.
- `capability_tier` in `data/catalog.json` is an assumption; benchmark results in `benchmarks/results.json` override it automatically.
- Re-verify prices on official pages at least monthly; update `prices_checked`.

## Layout
- `computecarbon/estimator.py` energy/cost per call · `carbon.py` grid + regions · `router.py` routing + explanations + strategy comparison · `savings.py` · `credits.py` credit pools, usage meters, carbon budget, chargeback · `tracking.py` task-level telemetry (SQLite, privacy-first) · `monitor.py` · `api.py` FastAPI · `__main__.py` CLI
- Phase 4: `tokens.py` model-specific token counts · `grid_data.py` + `scripts/fetch_grid_data.py` free grid data (cache in `computecarbon/data/grid/`, refreshed daily by `.github/workflows/monitor.yml`) · `dukegpt.py` institutional usage analysis · `uncertainty.py` Monte Carlo + sensitivity · `benchmarks/split_experiment.py` held-out routing · `benchmarks/power.py` + `scripts/mac_benchmark.sh` Apple Silicon energy measurement
- `extension/` Chrome extension (WXT/TS): `src/engine` shared calc, `src/adapters` per-site, `src/store` Dexie; build with `scripts/build_extension.sh` (bundle from `scripts/export_extension_bundle.py`); tests `npm test` + `npm run test:e2e`
- DukeGPT: `extension/src/adapters` `dukegpt` (Open WebUI page, reads reported usage) · `duke_gateway.py` Duke AI Gateway (key in env `DUKE_AI_GATEWAY_KEY`; chat refused unless `COMPUTECARBON_ALLOW_CHARGES=1`) · `model_match.py` gateway model names → energy method · `integrations/openwebui/` filter plugin (regenerate with `scripts/export_openwebui_filter.py`) · `DUKE_OIT_PILOT_PROPOSAL.md`
- `clean_energy.py` cleaner-hour patterns (EIA-930), EPA equivalencies, simulator; extension pre-send tip = `suggest()` in `extension/src/engine`
- `gateway.py` LiteLLM gateway (spend limit, fallbacks, retries, simulation) · `registry_sources.py` OpenRouter/Hugging Face normalizers (never mixed with official prices)
- Location-aware engine: `task_interpreter.py` (TaskSpec) · `calc.py` (Pint formulas, PUE once, water rules) · `attribution.py` (evidence levels L1–L4) · `infra.py` + `data/infra/` (PUE/WUE observations) · `infra_db.py` + `db/migrations/` · `data/infra/datacenters.json` + `ai_processing.json` (sites + evidence levels 1–5; rebuild `scripts/build_datacenter_db.py`, needs `pip install geonamescache`) · `bedrock.py` (CloudTrail inferenceRegion) · `engine.py` (pipeline + receipts) · `api_v1.py`
- Never turn missing or N/A water into zero; never infer location from IP/DNS/latency; CloudTrail gives a Region, not a building.
- `benchmarks/` 30 ground-truth tasks (`tasks.jsonl`) + 200-task dataset (`generate_tasks.py` seed 2026 -> `tasks_200.jsonl`), harness (llama.cpp/Ollama/LiteLLM backends, `--checkpoint` resume), `results_local.json` (30-task run), `results_200.json` (200-task run), `strategy_experiment.py` (frontier/cheapest/complexity/adaptive on observed rows -> `strategy_results.json`), `inspect_task.py` (Inspect AI), `routing_experiment.py`
- Phase 3 routing platform: `adaptive.py` (complexity, format verifier, Beta learner, choose) · `route_service.py` (plan/execute via gateway, escalation) · `runs.py` (RunStore SQLite + optional Supabase, metadata only) · `carbon_signals.py` (Electricity Maps average, WattTime marginal, shift only if controllable) · `enterprise.py` (anonymize usage CSV, departments, substitution savings ranges) · `monitor.py --update-log docs/update_log.json` (daily via `.github/workflows/monitor.yml`, commits to main: merge origin/main into dev before deploying)
- Running tests rewrites `benchmarks/routing_experiment.json`; `git checkout` it before committing.
- Work on the `dev` branch; merging to `main` deploys the live site, so ask the owner first.
- `scripts/export_web_data.py` + `scripts/build_web.py` → `docs/index.html` (GitHub Pages site, PWA) and `web/index.html`
- `tests/` pytest suite — run `python -m pytest -q tests` before every change.
