# Benchmark results

## 200-task run and routing-strategy experiment (2026-12-16)
**4 open models × 200 tasks (10 categories × 20) × 1 repeat at temperature 0 = 800 graded runs.** Tasks: `benchmarks/tasks_200.jsonl` (30 hand-written + 170 generated with seed 2026 by `benchmarks/generate_tasks.py`; every reference answer passes its grader, see `tests/test_benchmark_tasks.py`). Raw data: `benchmarks/results_200.json`; downloads on the website's Research page.

| Model (4-bit GGUF) | Fully correct (95% CI) | Electricity per success (modeled) | Time per success |
|---|---|---|---|
| Llama 3.2 3B Instruct | 64% (57–70%) | 0.032 Wh | 4.69 s |
| Qwen3 1.7B (thinking off) | 60% (53–66%) | 0.019 Wh | 2.82 s |
| Gemma 3 1B Instruct | 43% (36–50%) | 0.027 Wh | 3.97 s |
| SmolLM2 360M Instruct | 26% (20–32%) | 0.023 Wh | 3.33 s |

Strategies replayed on those observed outcomes (`benchmarks/strategy_experiment.py` → `strategy_results.json`; adaptive strategies over 50 random task orders):

| Strategy | Fully correct (95% CI) | Total electricity | Electricity per correct answer | Calls |
|---|---|---|---|---|
| Always the largest model (frontier) | 64.0% (57–70%) | 4.10 Wh | 0.032 Wh | 200 |
| Always the smallest model | 26.0% (20–32%) | 1.22 Wh | 0.023 Wh | 200 |
| Complexity rules, no retry | 28.5% (23–35%) | 2.34 Wh | 0.041 Wh | 200 |
| Complexity rules + retry on largest when the format check fails | 43.5% (37–50%) | 2.79 Wh | 0.032 Wh | 230 |
| **Adaptive (learns from graded outcomes)** | **58.8% (52–66%)**; 51–63% across orders | **2.88 Wh** | **0.024 Wh** | 200 |
| Adaptive with a perfect checker (upper bound) | 61.2% (54–67%) | 2.76 Wh | 0.023 Wh | 242 |
| Best single model in hindsight (reference) | 64.0% | 4.10 Wh | 0.032 Wh | 200 |

What it shows, and what it does not:
- The adaptive router used **30% less electricity** than always using the largest model, and 23% less per correct answer, for **5 percentage points fewer correct answers**; the 95% intervals overlap, so the quality difference is not established either way.
- It learned during the run: 56% correct over the first quarter of tasks, 61% over the last quarter.
- Rule-based complexity routing did worst: 160 of 200 tasks scored "low" and went to the smallest model. Wording-based complexity is a weak signal for these tasks.
- The format verifier caught only 9% of wrong answers, so escalation without a real grader (or user feedback) recovers little. That is why `/api/v1/route/feedback` exists.
- Measured: success, tokens, latency, retries. Modeled: energy (CodeCarbon CPU estimate; no power counters on the machine). Cost is not compared because local models have no API fee.
- Small open models on a CPU are not evidence about GPT, Claude or Gemini. Running the same 200 tasks on API models needs keys and money; see API_SETUP.md for the estimate.

## Earlier run (2026-12-13)
**Published run: 2026-12-13, 4 open models × 30 tasks × 3 repeats = 360 graded runs.** Raw data: `benchmarks/results_local.json`. Interactive view: the Lab page on the website.

| Model (4-bit GGUF) | Fully correct (95% CI) | Electricity per success | Time per success | Pareto frontier |
|---|---|---|---|---|
| Qwen3 1.7B (thinking off) | 67% (56–76%) | 0.019 Wh | 2.67 s | yes |
| Llama 3.2 3B Instruct | 61% (51–71%) | 0.039 Wh | 5.53 s | no |
| Gemma 3 1B Instruct | 48% (38–58%) | 0.023 Wh | 3.27 s | no |
| SmolLM2 360M Instruct | 31% (22–41%) | 0.025 Wh | 3.65 s | no |

Labels: quality and time **measured**; electricity **modeled** (CodeCarbon CPU estimate, the cloud machine exposes no power counters); CO2e uses 0.384 kg/kWh (US annual average, modeled).

## Findings
1. **Bigger was not better.** Qwen3 1.7B beat the larger Llama 3.2 3B on success (67% vs 61%) while using about half the electricity and time per successful task. The success gap itself is not statistically significant (paired exact McNemar test, 12 vs 7 discordant items, p ≈ 0.36).
2. **Where small models fail:** arithmetic. All four models scored 0–22% on math and 0–33% on financial calculations, while classification, question answering and coding were 89–100% for the three larger models.
3. **Pilot routing test:** choosing a model per task category (selected on two repeats, scored on the held-out third) reached 71% success at 0.018 Wh per success, versus 61% and 0.039 Wh for always using the largest model (12 vs 3 discordant items, exact p ≈ 0.035) and 67% for the best single model. `benchmarks/routing_experiment.py` reproduces this.
4. **Retries were rare** (2 of 360 runs needed a format re-ask), so retry costs mattered less than wrong-but-well-formatted answers.

## Limits
- Small open models on a CPU. Nothing here says how Claude, GPT or Gemini perform; run the Lab with your keys for that.
- The held-out repeats reuse the same 30 tasks (different random seeds), so the routing pilot tests stability, not generalization to new tasks.
- 30 tasks is small; confidence intervals are wide. The task set should grow to ~100.
- Graders check required facts and formats strictly (for example, the email task requires the literal words "Scope 2"); they do not judge writing quality.

## Held-out routing experiment (2026-12-17)
Policy learned on a stratified 50% of the 200 tasks, scored on the other 50%, repeated over 50 splits (target success 0.8). Energy is modeled (CodeCarbon CPU estimate); success, time and tokens are measured.

| Strategy | Success | Range across splits | Wh per task | Wh per success |
|---|---|---|---|---|
| Largest model (llama3.2-3b) | 63.8% | 58–68% | 0.0203 | 0.0318 |
| Smallest model | 25.3% | 21–29% | 0.0061 | 0.0241 |
| Complexity rules | 27.9% | 23–32% | 0.0117 | 0.0418 |
| ComputeCarbon | 63.9% | 58–69% | 0.0117 | 0.0183 |

ComputeCarbon matched the largest model's success with 42% less electricity per task on unseen tasks. Reproduce: `python benchmarks/split_experiment.py`.

## Measured energy on Apple M1 (2026-12-17)
200 tasks × 4 models on the owner's MacBook Air (Apple M1, 8 GB, macOS 26.2), Ollama 0.40.23, temperature 0, one trial. Chip power (CPU+GPU+ANE) from macmon every 150 ms, idle baseline 0.11 W subtracted. Excludes display, SSD, fans and adapter losses; no PUE. 0 errors, 0 retries.

| Model | Fully correct (95% CI) | Energy, 200 tasks | Per correct answer | Prefill:decode energy per token |
|---|---|---|---|---|
| qwen3:0.6b | 55.5% (48.6–62.2) | 0.166 Wh | 1.50 mWh | 2.4% |
| qwen3:1.7b | 53.0% (46.1–59.8) | 0.237 Wh | 2.24 mWh | 3.1% |
| gemma3:1b | 48.5% (41.7–55.4) | 0.366 Wh | 3.77 mWh | 4.4% |
| llama3.2:3b | 62.5% (55.6–68.9) | 0.678 Wh | 5.42 mWh | 4.0% |

Aggregates in `benchmarks/mac/results_mac_summary.json`; the 800-row file stays on the Mac (local branch `mac-results`) because the Mac has no GitHub sign-in.
