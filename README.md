# ComputeCarbon AI

Estimate, compare and optimize the money, electricity and carbon behind **successfully completed AI tasks**, and pick the model that does the job at the required quality for the least.

- **Website:** https://willbreeden935-droid.github.io/computecarbon-ai/ (GitHub Pages, served from `docs/`). Installable as an app: open it in Chrome or Edge and choose *Install*, or on iPhone use *Share → Add to Home Screen*.
- **Python toolkit + API:** this folder.
- **Benchmark Laboratory** (`#lab` on the site): a real, graded run of 4 open models on 30 business tasks, a Pareto frontier, CSV/JSON downloads, and a bring-your-own-key runner for Anthropic, OpenAI, Gemini, Mistral and DeepSeek. Results: BENCHMARK_RESULTS.md.

Project docs: AUDIT · ROADMAP · COMPETITIVE_ANALYSIS · DATA_CATALOG · MODEL_CARD · METHODOLOGY · RESEARCH_METHODOLOGY · BENCHMARK_RESULTS · API_SETUP · DEPLOYMENT · TEST_RESULTS · CHANGELOG.

## Location-aware estimates (new)
Type what you are using AI for on the homepage. You get electricity, carbon, data-center water, power-plant water and cost as low–high ranges, plus **how sure we are about where it ran**:
● L1 verified region (Amazon Bedrock + CloudTrail) · ◆ L2 region-constrained · ▲ L3 candidate regions · ? L4 unknown.
Official PUE/WUE from AWS, Google and Microsoft are applied once, missing water is shown as unknown (never zero), and every card explains its math. See METHODOLOGY.md, LIMITATIONS.md and VALIDATION_RESULTS.md. API: `uvicorn computecarbon.api:app` then `/docs` (endpoints under `/api/v1`).

## Experimentally validated routing (new, phase 3)
- **Research page**: 200 tasks × 4 open models, graded, and four ways of picking a model compared on those real results (adaptive routing: 30% less electricity than always using the largest model, 5 points fewer correct answers, overlapping confidence ranges). Data downloads included. Details: BENCHMARK_RESULTS.md.
- **Routing API**: `/api/v1/route/plan`, `/route/run`, `/route/feedback`; **grid signals** `/api/v1/grid/signal`; **company usage logs** `/api/v1/enterprise/analyze`. Keys stay on the server; see API_SETUP.md for what each needs and costs.

## Install (Mac or Linux, no GPU needed)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q tests          # unit + browser tests (browser tests need Playwright + Chromium, else skipped)
```

## Use it
```bash
python -m computecarbon route summarize --priority carbon     # recommend a model, with explanation
python -m computecarbon estimate claude-sonnet-5-5 --out 800  # energy / CO2e / cost for one call
python -m computecarbon strategies                            # compare routing strategies
python -m computecarbon monitor                               # run monitoring checks, append audit_log.jsonl
uvicorn computecarbon.api:app --reload                        # REST API, docs at http://127.0.0.1:8000/docs
python benchmarks/run_benchmark.py --backend litellm --models anthropic/claude-haiku-5-5 --trials 3   # benchmark API models with your key
python benchmarks/routing_experiment.py                       # pilot routing test on the published run
```

### API endpoints
| Method | Path | Purpose |
|---|---|---|
| GET | /models | catalog with prices, sources, assumptions |
| POST | /estimate | `{model_id, input_tokens, output_tokens, grid_zone?}` → energy/CO2e/water/cost ranges |
| POST | /route | `{task_type, quality, priority, max_cost_usd?, max_seconds?, approved_providers?, local_only?}` → recommendation + alternatives + explanation |
| POST | /strategies | `{task_type: count}` → largest / cheapest / rule-based / quality-constrained comparison |
| POST | /savings | `[{task_type, per_month, current_model}]` → annual savings |
| GET | /regions | cloud regions ranked by emissions for a workload |
| POST | /tasks, /tasks/call, /tasks/{id}/finish; GET /tasks/{id}, /overview | task-level telemetry (one ID per business task, all calls/retries/tools attached) |
| GET | /monitor | run monitoring checks |
| POST | /credits/meter | `{pools:[{provider, amount_usd, start, end}], usage:[{team, task_type, per_day, model_id}], carbon_budget_kg?, internal_carbon_price_usd_per_t?}` → credit meters, run-out dates, runway gained by routing, carbon budget, team chargeback |

### Record your own AI tasks (Python)
```python
from computecarbon.tracking import Tracker
t = Tracker("computecarbon.db")          # prompts are never stored
with t.task("email") as task:
    task.call(model_id="claude-haiku-5-5", input_tokens=400, output_tokens=300, seconds=2.1)
    task.done(succeeded=True)
print(t.portfolio())
```

## Run real benchmarks on your laptop
1. Install [Ollama](https://ollama.com) and pull two or more small open models (check exact tags on ollama.com/library).
2. `python benchmarks/run_benchmark.py --models <tag1> <tag2> --trials 3 --map <tag1>=gemma-4-26b-a4b`
3. On a Mac, run with `sudo` so CodeCarbon can read `powermetrics` (otherwise energy is labeled *modeled*).
4. Results go to `benchmarks/results.json`; the router uses them automatically instead of the assumed tiers.

## Rebuild the website
```bash
python scripts/export_web_data.py && python scripts/build_web.py   # writes docs/index.html (the live site)
git add docs && git commit -m "Update site" && git push               # GitHub Pages redeploys automatically
```
The site is a static, installable web app (manifest + offline service worker in `docs/`). To ship it later as a native desktop or mobile app, wrap `docs/` with Tauri/Electron (desktop) or Capacitor (iOS/Android) without changing the code.

See METHODOLOGY.md, DATA_SOURCES.md, BENCHMARK_RESULTS.md, COMPETITIVE_ANALYSIS.md, ROADMAP.md and MASTER_PROJECT_MEMO.md.

### Send real requests through the gateway (LiteLLM)
```python
from computecarbon.gateway import Gateway
gw = Gateway(spend_limit_usd=1.00, fallbacks=["gemini/gemini-3.6-flash"])
r = gw.complete("anthropic/claude-haiku-5-5", [{"role": "user", "content": "Summarize ..."}], simulate=True)  # simulate=False sends it
print(r.cost_usd, r.output_tokens, r.seconds, r.kwh, r.energy_label)
```
