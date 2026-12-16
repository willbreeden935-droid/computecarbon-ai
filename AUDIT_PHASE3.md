# Phase 3 audit and implementation plan (2026-12-16)

Goal: move ComputeCarbon AI from a simulation-based prototype to an experimentally validated routing and intelligence platform, keeping the current site, design and methodology.

## 1. What is functional today vs simulated

| Area | Status before phase 3 | Evidence |
|---|---|---|
| Website calculators (estimate, compare, savings, credits, trace, regions) | **Functional, modeled.** Real formulas on real public data (EcoLogits, eGRID, AWS/Google/Microsoft PUE/WUE, official prices). Energy for API models is modeled, never measured. | `computecarbon/engine.py`, `calc.py`, tests |
| "Calculate what I already used" (tokens, spend, credits, file/usage export) | **Functional**, in the browser | `web/template.html`, e2e tests |
| Model picker / router | **Simulated quality.** Success probabilities come from an assumed capability tier, not observations. | `router.p_success`, `psucc()` in the site |
| Strategy comparison on the Overview/Compare pages | **Simulated** (assumed success rates) | `router.compare_strategies` |
| Benchmark Lab published run | **Real experiment**, small: 4 local open models × 30 tasks × 3 repeats on CPU; quality, tokens and latency measured; energy is CodeCarbon's CPU estimate (modeled, no power counters) | `benchmarks/results_local.json` |
| Routing pilot | **Real but tiny** (30 tasks) | `benchmarks/routing_experiment.json` |
| Lab live runner (your key, your browser) | **Functional**, untested against paid APIs by us (no keys) | site `#lab` |
| LiteLLM gateway | **Functional code**, only exercised in simulation mode (no keys) | `gateway.py`, tests |
| FastAPI backend | **Functional locally**, not deployed (hosting needs the owner's OK) | `api.py`, `api_v1.py` |
| Bedrock + CloudTrail attribution | **Code complete, untested live** (no AWS keys) | `bedrock.py` |
| Database | **Local SQLite only**; Supabase schema written, not deployed | `infra_db.py`, `db/migrations/` |
| Live grid data (Electricity Maps / WattTime) | **Not integrated** (annual averages only) | — |
| Enterprise usage-log analysis | **Partial**: per-model totals from a CSV export in the browser; no departments, no substitution analysis | — |
| Monitor | **Functional, manual**: EcoLogits model list vs catalog, price staleness, scheduled price changes; not scheduled | `monitor.py` |

## 2. Prioritized plan (P1 = do now)

| # | Item | Priority | Needs money/keys? |
|---|---|---|---|
| 1 | 200-task benchmark, 10 categories × 20, answers correct by construction, deterministic graders; Inspect AI task file for the same dataset | P1 | No |
| 2 | Run all 200 tasks on 4 local open models (llama.cpp, CPU), recording measured tokens, latency, retries, failures, quality; CodeCarbon energy labeled modeled | P1 | No |
| 3 | Adaptive router that learns success rates from observed outcomes (Beta posteriors per model × category × complexity), complexity classifier, verification + escalation | P1 | No |
| 4 | Strategy experiment on observed data: frontier-only, cheapest, complexity-based, adaptive (format-check verifier, and oracle verifier as an upper bound), repeated over random orders with intervals | P1 | No |
| 5 | Backend `/api/v1/route/run` + `/route/feedback`: classify → select → run through LiteLLM → verify → escalate → store the run record (SQLite now, Supabase when configured) | P1 | Provider keys to run; works in plan-only mode without |
| 6 | Electricity Maps and WattTime clients; average vs marginal labels; time/region shifting only for controllable workloads | P2 | Free tiers need sign-up keys |
| 7 | Enterprise: anonymized usage-log analysis by department, substitution opportunities from observed success, savings report with ranges | P2 | No |
| 8 | Research dashboard page: strategy results, per-category results, downloads, versions, dates, reproduction steps | P2 | No |
| 9 | Scheduled monitor (GitHub Actions, free for public repos): EcoLogits/LiteLLM release and price-map changes flagged against the catalog; transparent update log | P2 | No |
| 10 | Paid API experiments (OpenAI, Anthropic, Google) on the 200 tasks | P3 | **Yes**: owner's keys; estimated cost in API_SETUP.md |
| 11 | Hosted backend + Supabase | P3 | Free tiers exist; paid tiers need the owner's OK |
| 12 | GPU power telemetry (NVML/Zeus) | P3 | Needs a machine with an NVIDIA GPU |

## 3. Hard limits stated up front
- No paid API was called and no hosting was created. API-model results will exist only after the owner adds keys.
- This sandbox has 4 CPU cores and no GPU or power counters, so local-model energy is CodeCarbon's CPU estimate (**modeled**). Tokens, latency, retries and quality are **measured**.
- The 4 local models (0.36B to 3B parameters) are far smaller than frontier APIs. Routing results show the method works on observed data; they do not predict how GPT or Claude models would score.

## 4. Status at end of phase 3 (2026-12-16)
Done and live: 200-task dataset, 800-run local benchmark, strategy experiment, Research page, adaptive routing API (plan, run, feedback, runs), run store with Supabase mirror, Electricity Maps/WattTime clients, enterprise log analysis (API + department view on the site), daily monitor and public update log, Inspect AI task file.
Built but not exercised against real services (needs keys and/or money; see API_SETUP.md): routed runs on commercial APIs, API benchmark of the 200 tasks, Supabase mirror, live grid signals, a hosted backend. Inspect AI could not be smoke-tested here because its tokenizer download is blocked by this sandbox's network; it should run on a normal machine.
Not done: measured (metered) energy, which needs a GPU or readable power counters; learning from real user feedback, which needs a hosted backend and users.
