# API setup

ComputeCarbon AI's public website needs **no keys**. Everything below is optional and only needed for live runs or future integrations. Never commit a key; use environment variables or the website's in-tab key box.

## Required credentials
None. The published site, the estimator, the router and the published benchmark run all work without keys.

## Optional: live AI model runs (Benchmark Laboratory, gateway)
| Provider | Where to get a key | Environment variable (Python) | Works from the website? |
|---|---|---|---|
| Anthropic | console.anthropic.com → API keys | `ANTHROPIC_API_KEY` | Yes (the site sends the `anthropic-dangerous-direct-browser-access` header) |
| OpenAI | platform.openai.com → API keys | `OPENAI_API_KEY` | Yes |
| Google Gemini | aistudio.google.com → Get API key | `GEMINI_API_KEY` | Yes |
| Mistral | console.mistral.ai → API keys | `MISTRAL_API_KEY` | Maybe (browser may block it); use Python if so |
| DeepSeek | platform.deepseek.com → API keys | `DEEPSEEK_API_KEY` | Maybe; use Python if so |

Each is pay-as-you-go. **Set a monthly spending cap in each provider's console first.** The Lab also stops before any call that could pass the limit you type in.

Python, from the repository folder:
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...   # only the providers you use
python benchmarks/run_benchmark.py --backend litellm --models anthropic/claude-haiku-5-5 gemini/gemini-3.6-flash --trials 3 --out benchmarks/results_api.json
```
API model names change; if a call fails with "model not found", check the provider's model list and pass the exact name.

## Optional: data sources
| Source | Key? | How to get it | Notes |
|---|---|---|---|
| OpenRouter model list | No | `python -m computecarbon.registry_sources --openrouter` | Reseller prices, stored separately and labeled as such |
| Hugging Face Hub | No for public models | `python -m computecarbon.registry_sources --hf Qwen/Qwen3-1.7B` | A free token (huggingface.co → Settings → Access Tokens) raises rate limits |
| Electricity Maps | Yes (free tier) | Sign up at portal.electricitymaps.com; the free tier gives live carbon intensity for 200+ regions for non-commercial use ([free tier page](https://electricitymaps.com/free-tier)) | Needed for carbon-aware scheduling (roadmap). Commercial use needs a paid plan |
| WattTime | Yes (free signup) | watttime.org → register | Marginal emissions alternative (roadmap) |
| Langfuse | Yes (free Hobby plan) | cloud.langfuse.com → project → API keys | Observability export (roadmap) |

## Optional paid integrations
- Electricity Maps commercial plans (pricing on request).
- Langfuse Core $29/month or Pro $199/month if usage passes the free 50k units ([pricing](https://langfuse.com/pricing)).
- A backend host for server-side routing: Render's cheapest paid web service is $7/month; a free instance exists with usage limits ([pricing](https://render.com/pricing)).

## Location-aware engine (added 2026-12-16)
The public website runs the whole Milestone 1 calculator in your browser with **no credentials**: task interpretation, modeled energy, official AWS/Google/Microsoft PUE and WUE, grid factors, evidence levels L1–L4, receipts and the model finder. The items below unlock the parts that need a server.

| Credential | What it unlocks | Where to get it | Cost | Without it |
|---|---|---|---|---|
| AWS access key with `bedrock:InvokeModel`/`Converse` and `cloudtrail:LookupEvents` (env `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`) | `POST /api/v1/inference/run` and `GET /api/v1/inference/{id}/location-evidence`: runs a task on Amazon Bedrock and reads the CloudTrail `additionalEventData.inferenceRegion` to upgrade the receipt to **L1 verified region** | AWS console → IAM → create a user/role with those two permissions; enable the models you want in Bedrock → Model access | Bedrock is billed per token at the model's price ([Bedrock pricing](https://aws.amazon.com/bedrock/pricing/)). Bedrock runtime calls are CloudTrail **management events**, visible in Event history without creating a trail ([AWS docs](https://docs.aws.amazon.com/bedrock/latest/userguide/logging-using-cloudtrail.html)) | Estimates only; Bedrock paths show "Processing region pending verification" (L2/L3) |
| `COMPUTECARBON_ALLOW_CHARGES=1` (server env) | Lets the server spend money on Bedrock calls | Set it yourself on the backend | — | `/inference/run` returns 403 so nothing is charged by accident |
| Supabase project URL + service key (`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`) | Hosted copy of the infrastructure database (`db/migrations/001_infrastructure.sql`, Postgres + PostGIS), shared history of observations and receipts | supabase.com → New project → Settings → API | Free plan $0 (500 MB database, 2 active projects, paused after 1 week idle); Pro from $25/month ([pricing](https://supabase.com/pricing)) | Local SQLite copy: `python -m computecarbon.infra_db` |
| Electricity Maps key (`ELECTRICITYMAPS_API_KEY`) | Hourly grid carbon instead of annual averages (endpoint stub in `/api/v1/carbon-intensity`) | portal.electricitymaps.com (free tier, non-commercial) | Free tier non-commercial; paid for commercial use | Annual averages (eGRID 2023 for US states, EcoLogits country mixes) |
| A backend host (Render or Railway) | Serves `/api/v1` publicly so the website or other apps can call it | render.com → New Web Service → `uvicorn computecarbon.api:app --host 0.0.0.0 --port $PORT` | Render free instance $0 (sleeps when idle) or $7/month smallest paid ([pricing](https://render.com/pricing)) | Run locally: `uvicorn computecarbon.api:app --reload`, docs at http://localhost:8000/docs |

Nothing in this list has been created or charged. Copy `.env.example` to `.env` (never commit it) and fill in only what you need.

## Routing platform, live grid signals and enterprise logs (added 2026-12-16, phase 3)
Everything below is built and tested with mocks or simulated calls. **None of it has been run against a paid service**, and no account was created.

| Credential (server env only) | Unlocks | Cost | Without it |
|---|---|---|---|
| Any provider key above (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `MISTRAL_API_KEY`, `DEEPSEEK_API_KEY`) **plus** `COMPUTECARBON_ALLOW_CHARGES=1` | `POST /api/v1/route/run`: classify → pick start model → run through LiteLLM → format check → escalate → record metadata. Each request also has its own spending limit (`spend_limit_usd`, default $0.05) | Pay per token at the provider's price | `/route/plan` still works (no model call); `/route/run` returns 403, or 503 if no key; `simulate: true` walks the whole path with mock replies |
| Same keys, for the benchmark | `python benchmarks/run_benchmark.py --backend litellm --tasks benchmarks/tasks_200.jsonl --models …` gives real API results for the 200 tasks | Estimated from the local run's token counts (84 input tokens per task on average, answers capped at 384 tokens): about **$9.50 for one pass over all 15 catalog models**, from $0.04 (Claude Haiku 5.5, GPT-6 Luna) to $3.21 (GPT-6.2 Astra). Reasoning models can use several times more output tokens, so budget **$30–100 for three repeats**. Set a provider spending cap first | Only the four local open models have results |
| `SUPABASE_URL`, `SUPABASE_SERVICE_KEY` | Every routed run is also posted to the `runs` table (`db/migrations/002_runs.sql`, RLS on) | Free plan $0; Pro $25/month | Local SQLite file `computecarbon_runs.db` (set `COMPUTECARBON_RUNS_DB` to move it) |
| `ELECTRICITYMAPS_API_KEY` | `GET /api/v1/grid/signal?zone=US-CAL-CISO`: **average** live carbon intensity (gCO2e/kWh) | Free tier for individuals/non-commercial; commercial use is a paid plan ([free tier](https://electricitymaps.com/free-tier)) | 503; annual averages are used for reporting |
| `WATTTIME_USERNAME`, `WATTTIME_PASSWORD` | `GET /api/v1/grid/signal?watttime_region=CAISO_NORTH&controllable=true`: **marginal** signal and shift advice | Free Basic plan: full marginal rate (MOER) for CAISO_NORTH only and a 0–100 percentile everywhere else ([data plans](https://watttime.org/docs-dev/data-plans/)); other regions' full MOER need a paid plan | 503 |
| none | `POST /api/v1/enterprise/analyze` with a usage CSV: department totals, model-swap opportunities and savings ranges | $0 | — |

Shifting advice is only given when `controllable=true` (batch jobs, self-hosted models, a cloud region you choose). For a provider API whose processing site you cannot choose, the endpoint says shifting would not change anything.

### Hardware for measured (not modeled) energy
The sandbox that produced the published runs has 4 CPU cores, no GPU and no readable power counters, so local-model energy is CodeCarbon's **modeled** CPU estimate. To get **measured** energy you need either an NVIDIA GPU (NVML via CodeCarbon or Zeus reads board power), a Linux machine with Intel/AMD RAPL counters readable (`/sys/class/powercap`), or an external wall-plug power meter. Proprietary APIs can never be metered by us; their energy stays modeled.

### Daily monitor
`.github/workflows/monitor.yml` runs every day (free on a public repository), checks PyPI releases, LiteLLM's public price list, EcoLogits model releases and scheduled price changes, and commits new findings to `docs/update_log.json` on `main`, which the site's Updates page reads. Because the bot commits to `main`, run `git merge origin/main` into `dev` before fast-forwarding `main`.

## Phase 4 (2026-12-17): all optional, nothing paid
- `EIA_API_KEY` (free registration at eia.gov/opendata) only if you want API v2 queries; the default path uses no-key bulk files.
- Singularity academic API: application pending approval; Open Grid Emissions bulk files are used meanwhile.
- WattTime free account for marginal signals (`WATTTIME_USERNAME`/`WATTTIME_PASSWORD`, backend only).
- Mac energy measurement: `bash scripts/mac_benchmark.sh` (installs nothing itself; needs Ollama and ideally `macmon`, or sudo for powermetrics).
- Keys stay in `.env` or GitHub Actions secrets, never in `docs/` or browser code.
