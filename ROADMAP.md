# Roadmap

## Done (v0.1, 2026-12-12)
- Estimator (EcoLogits) with ranges and status labels; carbon accounting (location-based, PUE once, embodied separate, water)
- Quality-constrained multi-objective router with escalation, constraints and explanations
- Strategy comparison (largest / cheapest / rule-based / routed) — modeled
- Savings calculator; regional comparison (40 Google Cloud regions + country grids)
- Task-level tracker (SQLite, no prompt storage, retention purge, OTel attribute mapping)
- Monitoring with audit log (model releases, price staleness, scheduled price changes, grid dataset versions)
- FastAPI API, CLI, 15 passing tests
- Credits & meters: provider credit pools, run-out projection, runway gained by routing, carbon budget, internal carbon price chargeback
- Public website on GitHub Pages, installable as an app (PWA)

## Next (priority order)
1. **Run real benchmarks** on a MacBook with Ollama (5–8 models, 3 trials, idle baseline). Expand tasks to ~100 with ground truth; add blinded human review for writing tasks.
2. Replace assumed capability tiers with measured success rates; add an ML router (logistic regression / XGBoost on task features) and SHAP attributions; compare against the rule-based and constrained routers; report routing regret.
3. Input-token energy model (prefill) calibrated on local measurements and ML.ENERGY data.
4. Live grid data: Electricity Maps or WattTime for hourly/marginal signals and carbon-aware scheduling of non-urgent batch jobs.
5. Gateway integration: LiteLLM callback / OpenTelemetry exporter so real traffic is tracked automatically.
6. Execute tasks from the website through the user's own API keys or local Ollama (needs a desktop wrapper or backend).
7. Image/video modalities (EcoLogits has video models), RAG and agent-workflow auto-capture.
8. Scheduled monitor (cron/Prefect), price page diff alerts, provider sustainability report tracking.
9. Live credit meters from provider usage/billing APIs (Anthropic and OpenAI usage and cost endpoints) instead of entered volumes.
10. Customer discovery: 15 interviews, 3 design partners.
