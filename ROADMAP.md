# Roadmap

Ordered by the master instructions' phases. Each item says what "done" means: it runs, passes tests and produces documented results.

## Done
**v0.1 (2026-12-12).** Estimator (EcoLogits) with ranges and labels; quality-constrained router with escalation; strategy comparison; savings; regions; task-level tracker (SQLite, no prompts stored); monitor with audit log; FastAPI API and CLI; credits and meters; request tracer; public PWA site.

**v0.2 (2026-12-13, `dev` branch).** Audit (AUDIT.md). Benchmark Laboratory with a real 4-model, 30-task, 3-repeat run and a bring-your-own-key live runner. LiteLLM gateway with spending limit, fallbacks and retry tracking. Registry fields (cached price, context, modalities, reasoning billing, verification date) plus Mistral and DeepSeek. OpenRouter and Hugging Face metadata normalizers. CI (ruff, pytest, Playwright). Honesty fixes on the Updates page and Overview stats.

## Phase 1: foundation (remaining)
1. **Shared data schema** across the five projects: every number carries `value`, `unit`, `label` (measured / provider-reported / modeled / assumed / unavailable / synthetic), `source_url`, `retrieved_at`. Done when the Lab, registry and estimator all export in it.
2. **Scheduled monitor**: GitHub Actions cron that runs `monitor.py` and the registry fetchers daily and opens a pull request (not a direct deploy) when prices or models change. Needs the user's OK because it touches the live site.
3. **Type checking** with mypy on `computecarbon/`; data validation (Pandera or pydantic) for catalog, locations and benchmark rows.

## Phase 2: flagship (Benchmark Laboratory) next steps
4. **Run the Lab on commercial models** with the user's keys (Claude Haiku/Sonnet, GPT-6 Luna/6.2 Sol, Gemini Flash-Lite/Flash, Mistral Small, DeepSeek Flash). About $1–3 at list prices for 27 tasks × 3 repeats × 8 models. Done when results replace `capability_tier` assumptions in the router.
5. **Grow the task set to ~100 items**, including longer documents (input-heavy tasks) and tool-using agent tasks. Add blinded human review for writing tasks and a calibrated model-based judge, validated against human labels before use.
6. **Measured local energy** on a Mac (powermetrics) or a Linux machine with RAPL/NVML, with an idle baseline, so the energy label for local runs becomes "measured".
7. **ML.ENERGY / AI Energy Score calibration**: compare EcoLogits per-token estimates with measured open-model data by GPU, batch size and output length; publish the error.

## Phase 3: intelligence and validation
8. **ML router** (logistic regression, then XGBoost) trained on Lab results with task features; compare against the rule-based router and "always the premium model" on held-out tasks; report routing regret with confidence intervals. Keep the rule-based router if ML doesn't beat it.
9. **Enterprise cost simulator**: current workload and spend in, optimized spend, failed-response cost, price sensitivity, rebound effect, local-vs-cloud total cost of ownership (hardware, utilization, depreciation, electricity). Embodied emissions kept separate.
10. **Carbon-aware scheduling** for batch jobs where the user controls location and timing: Electricity Maps (free tier key) or WattTime; immediate vs delayed emissions and cost, deadline constraints. DeepSeek's off-peak half price is a ready-made price-shift case.
11. **Alerts** when a newly benchmarked model dominates the current choice.

## Phase 4: professional experience
12. **Navigation redesign** to the 9 pages in the master instructions: Executive Dashboard, AI Model Explorer, Benchmark Laboratory, Intelligent Model Router, Workflow Analyzer, Carbon-Aware Scheduling, Enterprise Cost Simulator, Model Release Intelligence, Methodology and Data Sources.
13. Downloadable CSV on every table; one-page executive PDF report.
14. Accessibility pass (WCAG AA contrast, keyboard paths, colorblind-safe palette everywhere, not only the Lab).

## Phase 5: deployment and integration
15. Deploy the FastAPI backend (free tier, e.g. Render) so routing and the gateway can run server-side with the user's keys stored as secrets.
16. Langfuse and OpenTelemetry export from the gateway.
17. EnergyIQ link: use EnergyIQ's price and carbon-intensity series for scheduling, once EnergyIQ publishes a versioned data contract.
18. Customer discovery: 15 interviews and 3 design partners (COMPETITIVE_ANALYSIS.md has the script and pricing tests).
