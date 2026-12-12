# ComputeCarbon AI — Master's project memo (one page)

**Student:** Master of Environmental Management, Duke University (Business & Environment; Energy & Environment) · **Date:** December 2026

**Question.** Can AI workloads be measured and optimized on energy, emissions, cost, time and output quality together — and what is the least resource-intensive way to complete a given business task at the required quality?

**Why it matters.** Companies now spend heavily on AI APIs and are being asked about AI's environmental footprint, yet spend is tracked per call, emissions are rarely tracked at all, and nobody counts the resources wasted on failed or redone outputs. Choosing a frontier model for routine work multiplies cost and electricity.

**What was built (working prototype).** An open-source Python toolkit and API that (1) estimates electricity, CO2e, water and cost per AI call with uncertainty ranges using EcoLogits; (2) aggregates calls, retries and tool steps into one completed task with privacy-by-default telemetry; (3) recommends a model under quality, budget, latency, provider and data-residency constraints, pricing in the cost of escalation when a small model fails, and explains its choice; (4) compares cloud regions by grid intensity; (5) estimates annual savings; (6) monitors model releases and price changes with an audit trail. A plain-language website lets non-experts use all of this.

**Early modeled findings (not yet experimental).** For the same task, modeled electricity differs by roughly two orders of magnitude between the smallest and largest models in the catalog (for example about 0.1 Wh vs 24 Wh for a research task). Across a mixed 900-task workload, quality-constrained routing is modeled at about one-third of the cost of always using the largest model, with a higher modeled success rate than always using the cheapest model. These depend on assumed success rates and are hypotheses for the benchmark study.

**Rigor and honesty.** Every number is labeled measured, provider-reported, modeled or assumed. Closed-model energy is never presented as measured. PUE is applied once; embodied emissions are separate; marginal emissions are not claimed.

**Next steps (spring semester).** (1) Benchmark 5–8 open models on a laptop with measured energy and objective grading; (2) replace assumptions with measured success rates and test ML routing against baselines; (3) add hourly grid data for carbon-aware scheduling; (4) interview 15 enterprise AI, FinOps and sustainability leaders to test willingness to pay.

**Commercial path.** Open-source estimator for adoption; SaaS for teams; enterprise license or share-of-savings model for large AI spenders needing defensible disclosures.
