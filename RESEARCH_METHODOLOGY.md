# Research methodology

## Research question
Can routing each business task to the least resource-intensive AI model that still meets a required quality level reduce cost, electricity and emissions per **successfully completed task**, compared with using one premium model for everything, without a material loss of task quality?

## Hypotheses
- **H1:** A quality-constrained router lowers cost per successful task by at least 30% versus always using the premium model, with success rate within 3 percentage points.
- **H2:** The same router lowers modeled electricity and CO2e per successful task by at least 30%.
- **H3:** Counting failed attempts and retries changes the cost ranking of models for at least one task category (that is, the cheapest model per call is not the cheapest per success).
- **H4:** A learned router (logistic regression/XGBoost on task features) beats a transparent per-category rule on held-out tasks. If it does not, the rule is reported as the better choice.

## Literature and prior art (short)
EcoLogits (bottom-up LLM inference impacts, MPL-2.0); ML.ENERGY leaderboard and Hugging Face AI Energy Score (measured open-model energy); RouteLLM and commercial routers such as Not Diamond (cost/quality routing); Artificial Analysis (cost per benchmark task); carbon-aware routing papers listed in COMPETITIVE_ANALYSIS.md. The contribution targeted here is the completed-task unit with labeled uncertainty, measured on the user's own tasks.

## Data
Benchmark tasks with ground truth (`benchmarks/tasks.jsonl`); published local run; user-run API results; official price pages; EcoLogits and grid factors. See DATA_CATALOG.md.

## Mathematical method
- Success of model *m* on task category *c*: *k/n* with a 95% Wilson interval.
- Cost per success = Σ (API cost + electricity cost) over all runs including failures and retries ÷ number of fully correct runs. Same for kWh, CO2e and seconds.
- Pareto frontier over (success rate ↑, cost ↓, kWh ↓, seconds ↓).
- Paired comparisons between two policies on the same items: exact McNemar test on discordant pairs.
- Electricity for API models: EcoLogits (GPU energy per output token fitted on ML.ENERGY data, server overhead, PUE), reported as a range; emissions = energy × location-based grid factor; embodied emissions reported separately.

## Baselines
Always the premium/largest model; always the best single model; cheapest model with escalation; per-category rule router; (later) learned router.

## Evaluation and validation
Leave-one-repeat-out now; leave-tasks-out (new tasks) once the task set reaches ~100. Report sample sizes, intervals and p-values. Graders are deterministic; a model-based judge will only be added after agreement with human labels is measured.

## Pilot result (2026-12-13)
On 4 small open models, the per-category router reached 71% success versus 61% for always using the largest model (p ≈ 0.035) with 54% less modeled electricity per success. See BENCHMARK_RESULTS.md for limits. H1–H4 remain untested on commercial models.

## Sensitivity analysis
Prices (±50%, scheduled changes such as Gemini 3.6 Flash on 2027-01-01, DeepSeek off-peak), grid factor (location range per route), EcoLogits parameter ranges, success-rate interval bounds, and the rebound effect (higher usage after costs fall) in the cost simulator (roadmap).

## Uncertainty and limitations
Closed-model energy cannot be measured from outside; data-center locations are mostly unknown; local energy here is a CPU estimate; tasks are short; small sample.

## Reproducibility
Fixed seeds per repeat, model file digests, package versions, and commands in DEPLOYMENT.md. All raw runs are in the repository.

## Potential contribution
A public, reproducible method and dataset for "resources per successful business task," and evidence on whether routing reduces those resources at equal quality.
