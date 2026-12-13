# Changelog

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
