# Competitive analysis

Status: desk review, updated 2026-12-13 with web research (sources linked below). Feature and price claims come from vendor pages or press on the dates shown and should be re-checked before external use. We do not claim that no competing product exists.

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


## 2026-12-13 update: named competitors with sources

| Company / project | What it offers (as published) | Pricing seen | Overlap with ComputeCarbon | Source |
|---|---|---|---|---|
| **Not Diamond** | Model router (now focused on coding agents) choosing model and reasoning effort per step; claims 20–40% savings with no quality loss; metadata-only privacy mode | Pay-as-you-go $0.05 per million routed tokens; enterprise custom | Strong on routing. No energy or emissions objective seen | [notdiamond.ai/pricing](https://notdiamond.ai/pricing) (fetched 2026-12-13) |
| **Artificial Analysis** | Independent model benchmarks; Intelligence Index v5 (Oct 27, 2026) with cost per index task (e.g., $10.04/task for one top model) | Free public site; paid insights | Closest public "cost per task" data. No energy or emissions in the index article | [Intelligence Index v5](https://artificialanalysis.ai/es/articles/artificial-analysis-intelligence-index-v5) |
| **Sustainable AI Group, CLEER** | Dashboard estimating per-token energy for closed models (Claude, GPT, Gemini) by comparison with measured open models; water planned | Not stated | Direct overlap with our energy estimates; no routing or cost | [Computing, Sep 30 2026](https://www.computing.co.uk/news/2026/ai/new-dashboard-estimates-energy-consumption-of-claude-gpt-and-gemini) |
| **Neuralwatt** | Real-time per-request carbon tracking for AI workloads using grid intensity at run time; Cloud, Deploy, Optimize products; aimed at CSRD reporting | "Energy-based pricing", no figures | Overlap on carbon accounting for operators who control hardware; not a multi-provider API router | [GeekWire, Jun 16 2026](https://www.geekwire.com/2026/startup-led-by-microsoft-veterans-debuts-the-first-real-time-carbon-tracker-for-ai-workloads/) |
| **Hugging Face AI Energy Score** | Star ratings of measured GPU energy for open models on standard tasks | Free | Measured energy for open models; useful calibration source for us | [AI Energy Score](https://huggingface.github.io/AIEnergyScore) |
| **ML.ENERGY Leaderboard** | Measured inference energy on H100/B200 for open models | Free | Calibration data (EcoLogits fits on it) | [ml.energy](https://ml.energy/) |
| **OpenGateLLM (French government, Etalab)** | Open-source LLM gateway that returns EcoLogits kWh and kgCO2e min/max in each response's usage field | Open source | Shows "gateway + EcoLogits" is already done in the public sector; we must differentiate on task-level success accounting and routing | [docs](https://docs.opengatellm.etalab.gouv.fr/docs/functionalities/environmental_footprint) |
| **Langfuse** | Open-source LLM observability: traces, costs, evals; launched an AI gateway | Hobby free (50k units), Core $29/mo, Pro $199/mo, Enterprise $2,499/mo; $8 per extra 100k units | Telemetry and evals; no environmental metrics seen | [langfuse.com/pricing](https://langfuse.com/pricing) |
| **Portkey** | AI gateway with cost management | Its pricing URL now redirects to Palo Alto Networks' AI gateway page (observed 2026-12-13); treat ownership and pricing as unverified | Gateway, budgets, fallbacks | [portkey.ai/docs](https://portkey.ai/docs/product/product-feature-comparison) |
| **LiteLLM** | Open-source multi-provider SDK and proxy with spend tracking, budgets and fallbacks | Open source; enterprise tier | **We build on it** (`computecarbon/gateway.py`) | [docs.litellm.ai](https://docs.litellm.ai/) |

### What this changes
- "Gateway + EcoLogits numbers" is **not differentiating** (OpenGateLLM ships it). "Router that saves money" is **not differentiating** (Not Diamond, Martian, OpenRouter). "Closed-model energy estimates" is contested (CLEER, EcoLogits).
- The remaining, still-unverified opening is the **completed-task unit**: cost, energy and emissions per *successful* task, including retries and escalations, measured on the customer's own task set, with labeled uncertainty a sustainability team can defend. Artificial Analysis publishes cost per index task, but on public benchmarks, not the customer's tasks, and without energy.
- Commercial barrier: routers and gateways could add an EcoLogits column quickly. The defensible asset would be a growing, customer-specific benchmark corpus plus audit-ready methodology, not the calculator.

### Testable willingness-to-pay hypotheses (add to interviews)
1. A FinOps lead spending over $500k/yr on LLM APIs will pay for a 2-week benchmark of their own tasks if it shows at least 20% savings at equal measured quality (test: offer a paid pilot at $5k–$15k).
2. A sustainability lead will pay for audit-ready AI emissions estimates only if the method is accepted by their assurance provider (test: show METHODOLOGY.md to two assurance practitioners).
3. Teams already paying for Langfuse or a gateway prefer a plug-in over a new platform (test: ask which they'd adopt; build a Langfuse/LiteLLM callback first).

## 2026-12-17 update: browser-extension competitors (ComputeCarbon 2.0)

Checked on each store listing on 2026-12-17; machine-readable copy in `computecarbon/data/competitors.json` (shown on the website's Extension page). "Not stated" means the listing does not say.

| Tool | Sites | Energy | Carbon | Water | Ranges | Method (as listed) | Location | Users |
|---|---|---|---|---|---|---|---|---|
| ComputeCarbon | ChatGPT, Claude, DukeGPT | yes | yes | yes | low/central/high + labels | EcoLogits 0.12, M1-measured prefill, public code | evidence level 1-5, never guessed | not in a store yet |
| [InferenceCarbon](https://addons.mozilla.org/en-US/firefox/addon/inferencecarbon) | ChatGPT, Claude, Gemini | not stated | yes | not stated | confidence bands | research energy data + IEA grid | not stated | 1 |
| [AI Wattch (Antarctica)](https://addons.mozilla.org/addon/aiwattch/) | ChatGPT, Claude | yes | yes | not stated | not stated | "One-Token Methodology" | not explained; optional IP-lookup permissions | 30 |
| [AI Footprint: Water & Energy per Prompt](https://chromewebstore.google.com/detail/camfenjbkgfpcjfhfdobhnifcbcfbiac) | ChatGPT, Claude, Gemini | yes | not stated | yes | order of magnitude | Epoch AI 2025; Li et al. 2023 | not stated | 16 |
| [AI Impact Tracker](https://addons.mozilla.org/addon/ai-impact-tracker/) | ChatGPT, Claude, Gemini | not stated | yes | yes | disclaimer | "public data" | not stated | 16 |
| [EcoPrompt](https://chromewebstore.google.com/detail/glhfflceejioklhefnglbnokjnldmddj) | ChatGPT, Gemini, Claude | yes | not stated | yes | "illustrative" | not described | not stated | 24 |
| [My AI Impact](https://addons.mozilla.org/firefox/addon/my-ai-impact/) | ChatGPT | yes | yes | yes | not stated | token-based, sources not named | not stated | 1 |
| [EcoLogits](https://ecologits.ai/) | APIs (library) | yes | yes | yes | min/max | published methodology | user-chosen zone | n/a |
| [ML.ENERGY](https://ml.energy/) | open models (benchmark) | measured | n/a | no | measured | GPU measurement | n/a | n/a |

What this means:
- A per-prompt footprint meter is **not new**: at least six small extensions do it, all with very few users (1 to 30 on the listings checked). Awareness alone has not found a large audience.
- Few listings disclose their method in enough detail to check; only InferenceCarbon mentions confidence bands; none of those checked explains how it handles the processing location. ComputeCarbon's honest-uncertainty labels, location-evidence levels and public data are the clearest technical difference, but they are a quality difference, not a moat.
- The more defensible openings are the ones others do not attempt: institutional deployments (DukeGPT token usage, Open WebUI plugin, gateway connector), decision help before sending (lighter-model tip), and completed-task accounting.
- Gaps to close: Chrome Web Store listing, Gemini support, testing on live signed-in pages.
