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
