# ComputeCarbon AI: technical and commercial audit

Audit date: 2026-12-13. Scope: the `main` branch as deployed at https://willbreeden935-droid.github.io/computecarbon-ai/ (commit b4b8b31), the Python package, data files, docs and deployment. Work after the audit is on the `dev` branch.

How it was checked: code review of every module; `pytest` (16 tests passing at audit start); the built site opened in headless Chromium at 1280 px and 390 px with screenshots of every page; official pricing pages re-read on 2026-12-13; competitor research (see COMPETITIVE_ANALYSIS.md). The live github.io URL can't be fetched from the build sandbox, so browser checks ran on the identical `docs/index.html` file that GitHub Pages serves.

Status key: **Works** (runs and produces documented results) · **Partial** · **Simulated/assumed** (runs, but on assumptions or example data) · **Broken** · **Missing**.

## 1. Feature inventory

| Feature | Status at audit | Evidence and notes |
|---|---|---|
| Overview page (hero, demo window, stats) | Works | Stats are computed from data at build time, not typed in. One stat said "11 AI models priced from official pages", which overstated it: 2 of those were self-hosted models with no price. **Fixed**: now counts only API models with provider-reported prices. |
| Best AI (model picker / router) | Simulated/assumed | Routing logic works and is unit-tested. Success probabilities are an **assumed** logistic curve on `capability_tier`, which is our own editable guess, not a benchmark. The page says so. |
| Request tracer | Works (modeled) | Step-by-step EcoLogits port matches EcoLogits energy exactly (unit test). Data-center locations are labeled verified / provider-reported / assumed with sources. Layout issues fixed on 2026-12-12 (map scaling, table, phone layout). Missing routes for Mistral and DeepSeek. **Fixed**. |
| Compare | Works (modeled) | Energy is EcoLogits estimates with ranges; prices from official pages. |
| Savings calculator | Simulated/assumed | Math works; portfolio is example data (labeled). Savings depend on the assumed success rates above. |
| Credits and meters | Simulated/assumed | Pool run-out, routed runway, carbon budget and chargeback work and are tested. Teams and pools are example data (labeled). Mobile layout was broken (inputs cut off). **Fixed** 2026-12-12. |
| Workflow explorer (retry-adjusted) | Simulated/assumed | Works; example workflow; retries are user inputs, not observed. |
| Regions (grid carbon) | Works (static) | Annual average factors from EcoLogits and Google Cloud (via CodeCarbon). No live or hourly data. Amber vs green bars are also labeled with numbers, so color is not the only cue. |
| Updates ("Live intelligence") | **Misleading** | The page said the monitor "checks model releases daily", but nothing schedules it; the page is a snapshot from the last build. **Fixed**: renamed "Model and price watch", wording now says it is a build-time snapshot and not yet scheduled. |
| Method | Works | Explains labels, formulas, limits and sources. |
| Benchmarks | **Missing** | `BENCHMARK_RESULTS.md` correctly said no benchmark had been run. **Built**: Benchmark Laboratory (see section 4). |
| Downloads (CSV/PDF) | Missing | No export anywhere. **Partly fixed**: Lab exports runs as CSV and full results as JSON. Other pages still have none. |
| FastAPI backend (`computecarbon/api.py`) | Works locally, not deployed | Endpoints tested with FastAPI's TestClient. The public site is static; no server is running. |
| Real request routing | Missing | Nothing could send a real request. **Built**: `computecarbon/gateway.py` on LiteLLM (simulation-tested; real calls need the user's keys). |
| PWA / desktop install | Works | Manifest, icons and service worker; cache version bumped on deploy. |

## 2. Data quality

| Item | Finding |
|---|---|
| Model prices | Re-checked 2026-12-13 on Anthropic, OpenAI and Google pages. Claude and Gemini unchanged. **GPT-6.2 Astra** is no longer shown in OpenAI's standard table (only the Fast tier at $24/$120), so its $8/$40 standard price is now labeled **assumed, re-verify**. GPT-6 Luna's standard price stays assumed. |
| Registry fields | Catalog had price, source, status and an assumed capability tier only. **Added**: cached-input price, context window (only where the provider states it), modalities, reasoning/thinking billing, hardware ("not disclosed" for closed models), last-verified date, pricing basis, registry version. Release dates were not on the pricing pages, so they are left empty rather than guessed. |
| Providers | Only Anthropic, OpenAI, Google and two self-hosted models. **Added** Mistral Large 3, Mistral Medium 3.5, Mistral Small 4 (official prices) and DeepSeek V4.1 Flash (price assumed: the official table was garbled when read; peak/off-peak pricing noted). |
| Parameter counts | Never filled in by us for closed models. EcoLogits' own estimates are used only inside the energy model and are labeled modeled. |
| Grid factors | Annual averages (EcoLogits 0.12.0 mixes, EPA eGRID2023 state rates, Google Cloud region data via CodeCarbon 3.3.3). No hourly or marginal data, so carbon-aware *timing* claims are not possible yet. |
| Task token counts | `task_types` token counts and difficulty are assumptions (labeled). The Lab now provides observed token counts for small open models. |
| Synthetic data | Savings portfolio, credit pools/teams, workflow steps: example data, labeled on each page. |

## 3. Security and reliability

- No API keys, tokens or secrets in the repository (searched for key patterns).
- The new Lab sends a user-supplied key straight from the browser to the chosen provider. The key is kept in memory only (never written to storage), uses `type=password`, and is sent only to the provider's own API host. Anthropic requires the `anthropic-dangerous-direct-browser-access` header for this, which we set; users are told to use a key with a spending cap. Mistral and DeepSeek may block browser calls (CORS); the page says so and points to the Python runner.
- A hard spending limit is enforced before every live call (worst-case cost at the token cap).
- Dependencies are pinned for EcoLogits and CodeCarbon; LiteLLM is new (≥1.80). No CI existed. **Added** GitHub Actions CI (ruff + pytest + Playwright) on `dev`/`main`.
- The service worker is network-first, so stale caches can't hide fixes for long.

## 4. What was built after the audit (dev branch)

1. **Benchmark Laboratory** (`#lab`): 30 graded tasks in 10 categories (summarization, data extraction, financial analysis, coding, sustainability reporting, math, question answering, classification, two-step agent workflows, writing), 4 open models run locally (SmolLM2 360M, Gemma 3 1B, Qwen3 1.7B, Llama 3.2 3B), 3 repeats each, every run recorded (tokens, reasoning tokens, latency, retries, quality, modeled energy and emissions, model file digest, timestamp). Pareto frontier, 95% confidence intervals, category matrix, CSV/JSON download, and a bring-your-own-key live runner for Anthropic, OpenAI, Gemini, Mistral and DeepSeek with a spending stop and a simulation mode.
2. **LiteLLM gateway** (`computecarbon/gateway.py`): one request format, token/latency/retry tracking, catalog-first pricing, fallbacks, spending limit, EcoLogits energy, simulation mode.
3. **Registry upgrade**, **Mistral and DeepSeek** support across the site (including tracer routes with documented locations), **honesty fixes** above, **CI**, **ruff**, **browser tests**.

## 5. Known gaps (see ROADMAP.md)

- Success rates for the large commercial models are still assumed until someone runs the Lab with real keys. The published benchmark covers small open models only.
- Energy for the published run is a CodeCarbon CPU estimate (no RAPL or GPU counters in the cloud sandbox), so it is **modeled**, not measured.
- No live grid data (Electricity Maps needs a key), so no carbon-aware scheduling yet.
- No ML router: the transparent rule-based router stays until there is enough benchmark data to train and beat it.
- OpenRouter and Hugging Face Hub metadata ingestion, Langfuse/OpenTelemetry export, Optuna/XGBoost, vLLM and NVML are not integrated yet. Hugging Face and the OpenRouter API are not reachable from the build sandbox; they will work from a normal computer.
- Navigation still follows the old structure; the 9-page structure in the master instructions is planned (ROADMAP.md).
