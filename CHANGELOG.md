# Changelog

## 0.9.0 (2026-12-17) ComputeCarbon 2.0, phases 3-4: Clean Energy AI, competitive matrix
### Added
- Extension: "Before you send" tip when a draft looks like a short email or summary and the same app has a model with at least 3x lower modeled energy per token. Read locally, never stored, never switches the model; can be dismissed or turned off. Dashboard shows an EPA equivalency next to carbon.
- `computecarbon/clean_energy.py`: hour-of-day carbon pattern per US balancing authority (last 7 days of EIA-930-based estimates; not a forecast), EPA equivalencies, cumulative simulator. API `/api/v1/clean/hours`, `/api/v1/clean/simulate`.
- Website Clean Energy AI page: benchmark evidence by task type, cleaner-hours chart, impact simulator with EPA comparisons.
- Competitive matrix of 6 footprint extensions plus EcoLogits and ML.ENERGY (`computecarbon/data/competitors.json`, COMPETITIVE_ANALYSIS.md, Extension page).

## 0.8.0 (2026-12-17) ComputeCarbon 2.0, phase 2: data center intelligence
### Added
- `computecarbon/data/infra/datacenters.json` (built by `scripts/build_datacenter_db.py`): 30 Google campuses, 24 AWS regions and 4 Microsoft geographies with latest published PUE/WUE, location-based grid factor and a GeoNames map point (the named town, never a building).
- `computecarbon/data/infra/ai_processing.json`: 15 AI service / deployment options (Bedrock in-Region, geographic and global profiles; Azure Standard, Data Zone, Global; Vertex regional and global; OpenAI data residency; Anthropic inference_geo; consumer apps; DukeGPT) with location-evidence level 1-5 and provider documentation links.
- API: `/api/v1/infrastructure/datacenters`, `/api/v1/infrastructure/processing`.
- Website Data centers page: request-to-environment flow, per-site 1 kWh comparison, map and table, location-evidence table.

## 0.7.0 (2026-12-17) DukeGPT integration
### Added
- Extension v0.2: DukeGPT (chat.ai.duke.edu, Open WebUI) adapter. Reads the model name and the token usage Open WebUI reports per answer (labeled provider-reported). Duke models matched by name (EcoLogits), by parameter count (PUE 1.1-1.8 assumed, water unavailable), or a wide assumed range. Water can now be "not available" (never zero) across meter, history and dashboard. Dashboard DukeGPT section.
- `computecarbon/duke_gateway.py`: Duke AI Gateway (LiteLLM) connector: list models, model config and key budget (if permitted), compare footprints without requests, receipts from reported usage. Billed chat refused unless charges are explicitly allowed. API: `/api/v1/duke/gateway/models`, `/duke/gateway/compare`, `/duke/receipt`.
- `computecarbon/model_match.py`: gateway model names to an energy method; version suffixes match, look-alikes (gpt-4.1-nano vs gpt-4.1) do not.
- `integrations/openwebui/computecarbon_filter.py`: Open WebUI filter that adds an environmental receipt after each answer; tested on a separate local Open WebUI 0.14.
- Website DukeGPT page: the three pathways. `DUKE_OIT_PILOT_PROPOSAL.md` (data needed, validation, 8-week pilot, draft outreach not sent).
- Tests: 19 vitest, 28 extension browser checks (fixture) + 5 against a real local Open WebUI, 15 new pytest.

## 0.6.0 (2026-12-17) ComputeCarbon 2.0, phase 1: browser extension
### Added
- Chrome extension v0.1 (`extension/`, WXT + TypeScript, Manifest V3): on-page meter for chatgpt.com and claude.ai with tokens, electricity, carbon, water, model, processing-location level and limitations; live estimate while streaming; handles regenerate, stopped answers, refresh, model switching, multiple tabs.
- Local "My footprint" page: IndexedDB history (numbers only), day/week/month/year, by service/model/task type, scenario for smaller models, CSV/JSON export, delete, pause, per-site switch.
- Shared TypeScript calculation engine and versioned public data bundle (`docs/bundle/v1.json`).
- Website: new headline and actions, Extension page with install guide and a labeled simulation.
- Tests: 13 engine unit tests (vitest) and 20 browser checks (Playwright, built extension against fixture pages).
- AUDIT_V2.md, PRIVACY.md.

## 0.5.0 (2026-12-17) Zero-cost validation (phase 4)
### Added
- Held-out routing experiment (50 stratified train/eval splits): ComputeCarbon routing matched the largest model's success (63.9% vs 63.8%) with 42% less electricity per task; results on the Research page and in `benchmarks/split_results.json`.
- Free grid data: EIA-930 hourly fuel mix for 15 US balancing authorities with transparent operational and lifecycle factors, EPA eGRID 2023 states, Open Grid Emissions 2024, Ember 2025, NESO GB forecast. Freshness tiles and a North Carolina cross-check on the Regions page. Refreshed daily by GitHub Actions.
- Model-specific token counting (`computecarbon/tokens.py`) with exact/estimated labels; exact OpenAI o200k counts in the browser.
- DukeGPT Intelligence page: anonymized usage import, per-token and per-task energy and carbon, annual totals, model and region scenarios, clearly marked unknowns and a data request checklist.
- Monte Carlo uncertainty and sensitivity (tornado) on the Method page; emission-factor type table.
- Apple Silicon measurement kit: `benchmarks/power.py`, `scripts/mac_benchmark.sh`, `scripts/hardware_profile.py`.
- Measured Apple M1 energy for 800 runs (4 models): Research page section and `benchmarks/mac/results_mac_summary.json`; prefill measured at 2.4–4.4% of decode energy per token.
- API: `GET /api/v1/grid/public`, `POST /api/v1/dukegpt/analyze`.

## 0.4.0 (2026-12-16) Experimentally validated routing (phase 3)
### Added
- 200-task reproducible dataset (10 categories × 20, seed 2026) and an 800-run graded benchmark on four local open models; resumable harness (`--tasks`, `--checkpoint`).
- Strategy experiment on observed outcomes: frontier, cheapest, complexity rules (with and without escalation), adaptive Thompson-sampling router, oracle and hindsight references. Results in BENCHMARK_RESULTS.md and the new Research page (downloads, model hashes, dates, reproduction commands).
- Adaptive routing service: `/api/v1/route/plan` (no model call), `/route/run` (LiteLLM, per-request spending limit, format check, escalation; 403 unless `COMPUTECARBON_ALLOW_CHARGES=1`), `/route/feedback`, `/runs`. Run metadata in SQLite with optional Supabase mirror (`db/migrations/002_runs.sql`); prompt text is never stored.
- Live grid signals: Electricity Maps (average) and WattTime (marginal, or percentile on the free plan) at `/api/v1/grid/signal`; shift advice only when the workload is controllable.
- Enterprise usage-log analysis (`/api/v1/enterprise/analyze`): text columns dropped, users hashed, department cost and emissions, model-swap opportunities with savings ranges from observed or assumed success rates. The website's usage-export upload now shows a department breakdown. Example log in `data_sources/samples/`.
- Daily monitor workflow: PyPI releases, LiteLLM price cross-check (flagged, never auto-applied), EcoLogits model releases, scheduled price changes; public log in `docs/update_log.json`, shown on the Updates page.
- Inspect AI task file for the 200 tasks (`benchmarks/inspect_task.py`).
### Changed
- Assumed success-rate priors are centred on the catalog rate and worth four observations, so a few real outcomes override them.

## 0.3.1 (2026-12-16) Your own usage + light redesign
### Added
- Homepage tab "Calculate what I already used": pick your model or enter your own (name, size in billions of parameters, optional prices); give usage as tokens, money spent, credits (credits × $ per credit), pasted text, or an uploaded file. CSV usage exports (columns like model, input/prompt tokens, output/completion tokens, requests, cost) are read row by row on your device, matched to known models, with unknown models counted against a stand-in you choose (labeled assumed). PDFs are sized by page count; other files are counted as input text. Spend and credits are converted to tokens with list prices and a typical input:output mix (0.5x–2x range, labeled).
### Changed
- New always-light design: frosted-glass cards, teal-to-blue accents (Okabe-Ito blue), soft grid background, pill navigation. Dark mode removed at the owner's request; meaning still carried by shapes and words, not color.

## 0.3.0 (2026-12-16) Location-aware engine, Milestone 1
### Added
- New homepage: "What are you using AI to accomplish?" with example tasks, advanced options (model, access path, region, number of tasks, token sizes, quality, priority, retries) and three actions: Estimate my AI task, Find the best model, Run and track my task. Every result card has "How was this calculated?". Receipt download as CSV, print to PDF, and a local log (metadata only).
- `computecarbon/task_interpreter.py`: Pydantic TaskSpec, rule-based local analyzer shared with the website (`data/task_rules.json`), tiktoken counts when text is supplied, prompt text never stored.
- `computecarbon/calc.py`: Pint-checked formulas; PUE applied once (double application refused); onsite water only with an IT-kWh WUE; N/A and missing water never zero; generation water and embodied kept separate; market-based needs a documented factor.
- `computecarbon/attribution.py`: evidence levels L1–L4 for 11 access paths, including Bedrock in-Region and US/EU/Global profiles, Vertex, Azure, Claude `inference_geo=us`, Mistral EU, DeepSeek.
- `computecarbon/infra.py` + `data/infra/efficiency_observations.json`: 250 PUE/WUE observations from AWS (20 Regions, 7 geographies, 2022–2025), Google (35 campuses, 2026 Q2) and Microsoft (FY24–FY25), with value, original text, status, period, definition, source and extraction method. `scripts/import_efficiency.py` rebuilds it (and accepts AWS's official CSV).
- `computecarbon/infra_db.py` (local SQLite, append-only triggers) and `db/migrations/001_infrastructure.sql` (Supabase Postgres + PostGIS schema with the full table set).
- `computecarbon/bedrock.py`: Bedrock Converse run, CloudTrail lookup and `inferenceRegion` parsing; "Processing region pending verification" until confirmed. Refuses to run without explicit charge authorization.
- `/api/v1` endpoints: tasks/analyze, impact/estimate, models/recommend, inference/run, inference/{id}/receipt (JSON/CSV), inference/{id}/location-evidence, models, infrastructure/regions, infrastructure/efficiency, infrastructure/deployments, carbon-intensity, sources, data/freshness.
- 34 new tests (formulas, boundaries, evidence levels, CloudTrail fixtures, interpreter, API, homepage end-to-end).
- Every result card shows an always-visible "Where this comes from" list: each input, its source (linked) and a plain tag (◆ Official data, ▲ Estimate, ✎ From your task, ? Not published).
- Docs: LIMITATIONS.md, VALIDATION_RESULTS.md (`scripts/validate_engine.py`), STATUS_2026-12-16.md, `.env.example`; API_SETUP, METHODOLOGY, DATA_SOURCES updated.

## 0.2.0 (2026-12-13, branch `dev`)
### Added
- Benchmark Laboratory page (`#lab`): published run of 4 open models × 30 tasks × 3 repeats, Pareto frontier, 95% confidence intervals, category matrix, run explorer, CSV/JSON download, bring-your-own-key live runner (Anthropic, OpenAI, Gemini, Mistral, DeepSeek) with spending stop and simulation mode.
- Benchmark harness rewrite: llama.cpp, Ollama and LiteLLM backends; reasoning tokens; retry policy; JSON, label and word-limit graders; two-step agent workflows; per-success cost/energy/time; Wilson intervals; Pareto filter.
- 17 new benchmark tasks (30 total) across 10 categories.
- `computecarbon/gateway.py`: LiteLLM gateway with spending limit, fallbacks, retry tracking, catalog-first pricing, EcoLogits energy, simulation.
- `computecarbon/registry_sources.py`: OpenRouter and Hugging Face Hub normalizers (kept separate from official prices).
- Registry fields: cached input price, context window, modalities, reasoning billing, hardware, last verified, registry version.
- Models: Mistral Large 3, Mistral Medium 3.5, Mistral Small 4, DeepSeek V4.1 Flash. Tracer routes for Mistral (global/EU/US) and DeepSeek (China).
- `scripts/fetch_models.sh`, `benchmarks/local_models.json`.
- CI workflow (ruff, pytest, Playwright), `ruff.toml`, browser end-to-end tests.
- Docs: AUDIT, ROADMAP (rewritten), DATA_CATALOG, MODEL_CARD, API_SETUP, RESEARCH_METHODOLOGY, TEST_RESULTS, DEPLOYMENT, this changelog.
- Trace: "Paste what you asked the AI" box. Counts prompt and reply tokens in the browser (never sent or saved), guesses the task type, and shows cost at list price.
### Changed
- GPT-6.2 Astra standard price relabeled assumed (not shown in OpenAI's standard table on 2026-12-13).
- Updates page renamed "Model and price watch" and no longer claims daily checks.
- Overview stat counts only API models with provider-reported prices.
### Fixed
- Layout fixes from 2026-12-12 (tracer map, tables, credits and phone forms) carried forward.

## 0.1.0 (2026-12-12)
Initial platform: estimator, router, tracer, compare, savings, credits, workflows, regions, monitor, API, CLI, PWA site.
