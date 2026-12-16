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
