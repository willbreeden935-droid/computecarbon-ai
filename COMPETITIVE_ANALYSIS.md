# Competitive analysis

Status: desk review from general knowledge plus a December 2026 literature search. Product feature claims should be re-verified on each vendor's site before external use.

| Category | Examples | What they do | Gap ComputeCarbon targets |
|---|---|---|---|
| Open-source impact estimators | EcoLogits, CodeCarbon | Per-request energy/CO2e (EcoLogits) or local job energy (CodeCarbon) | Not task-level, no quality or routing. **We build on them** rather than compete. |
| Energy benchmarks | ML.ENERGY Leaderboard, Hugging Face AI Energy Score, MLPerf | Measured energy for open models/hardware | Benchmarks, not decision tools; no enterprise cost or success accounting |
| Model routers | RouteLLM (open source), Not Diamond, Martian, OpenRouter auto-routing | Route prompts to cheaper/better models | Optimize cost/quality; carbon and electricity are not first-class objectives; no audit-grade environmental labels |
| LLM gateways | LiteLLM, Portkey, cloud AI gateways | Unified API, spend tracking, fallbacks | Spend per call, not per successful task; no emissions |
| LLM observability | Langfuse, Helicone, Arize, Datadog LLM Observability, OpenTelemetry GenAI | Traces, cost, latency, evals | Rich telemetry; environmental impact absent or add-on |
| Cloud carbon tools | Google Cloud Carbon Footprint, AWS CCFT, Microsoft Emissions Impact Dashboard | Account-level cloud emissions | Monthly, service-level; can't attribute to an AI task or a third-party API |
| Academic energy/carbon-aware routing | e.g., arXiv 2512.04088; "GAR: Carbon-Aware Routing for LLM Inference via Constrained Optimization" (arXiv 2605.11603); real-time cleanest-grid routing (arXiv 2608.06188); TU Delft multi-model routing for energy-efficient code generation | Show the idea is technically viable | Research prototypes; **the concept of carbon-aware routing is not novel** |

## Differentiation hypothesis (to be tested, not claimed)
The combination of (1) **completed-task accounting** that includes failed attempts and escalations, (2) **quality-constrained** routing with explicit success probabilities, (3) **labeled environmental estimates** with uncertainty that a sustainability team can defend, and (4) a **finance-readable savings case** — packaged for non-engineers.

## Customer profiles
1. **Head of AI platform / FinOps** at a 1,000–10,000-employee company spending $250k–$5M/yr on LLM APIs. Pain: spend growth, model sprawl.
2. **Sustainability / ESG lead** who must report Scope 3 (purchased services) and answer "what is our AI footprint?" Pain: no defensible numbers.
3. **CIO at a regulated firm** (finance, health) choosing between APIs and self-hosting for data-security reasons.

## Interview questions (10)
1. How much did you spend on AI APIs last quarter, and who owns that budget?
2. How do teams choose which model to use today?
3. Do you know what share of AI outputs are rejected or redone?
4. Has anyone asked you for AI-related emissions or energy figures? Who, and for what report?
5. What would you need to trust an emissions estimate for a closed model?
6. Would you let a tool automatically switch models if quality stayed above a threshold you set?
7. What data may never leave your environment?
8. Which tools already see your AI traffic (gateway, observability)?
9. What saving would justify a new vendor (percent of AI spend)?
10. Who signs off on a purchase like this, and how long does it take?

## Testable pricing hypotheses
- **Free / open-source core** (estimator, CLI) to build trust and adoption.
- **Team SaaS**: $500–$2,000/month by tracked task volume; dashboard, routing recommendations, savings reports.
- **Enterprise**: 10–20% of verified annual API savings, or $50k–$150k/yr license with on-premises deployment, SSO, audit exports for CSRD/ISSB disclosures.
- **API**: per 1,000 routed tasks.
Validate with ≥15 interviews and 3 design partners before committing.
