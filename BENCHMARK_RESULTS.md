# Benchmark results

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
