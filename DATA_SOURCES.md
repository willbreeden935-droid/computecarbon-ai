# Data source registry

Status key: **integrated** (used in code now) · **planned** (verified to exist, not wired in) · **not used**.
Access/licence facts were checked on 2026-12-12 where marked ✔; others should be re-verified before use.

| Source | What it provides | Status | Access / licence | Coverage & update | Measurement boundary / limitations |
|---|---|---|---|---|---|
| EcoLogits 0.12.0 ✔ | Model parameter estimates (312 models), energy regression (GPU + server), PUE/WUE per provider, country electricity mixes (GWP, water, PE, ADPe) | integrated | pip, MPL-2.0 | Major API providers + HF models; releases several times a year | Energy depends only on **output** tokens in 0.12; closed-model sizes are estimated ranges; facility-level energy (IT × PUE) |
| CodeCarbon 3.3.3 ✔ | Local CPU/GPU/RAM energy tracking; Google Cloud region carbon table (40 regions); country energy mix | integrated (regions, benchmark harness) | pip, MIT | Region table as packaged; local tracking any time | On Macs, measured only with `powermetrics` (sudo); otherwise TDP-based estimate → labeled *modeled* |
| Anthropic pricing page ✔ | $/M tokens | integrated | public web | checked 2026-12-12 | Haiku 5.5 has a >100k-token tier (modeled) |
| OpenAI pricing page ✔ | $/M tokens | integrated | public web | checked 2026-12-12 | Page shows two tables; GPT-6 Luna standard price inferred, marked *assumed* |
| Google Gemini API pricing ✔ | $/M tokens, scheduled 2027 price change | integrated | public web | checked 2026-12-12 | Gemini 3.6 Flash rises on 2027-01-01 (monitor flags it) |
| Google Cloud region carbon | g CO2e/kWh by region | integrated via CodeCarbon | public | annual | Location-based annual average; Google's carbon-free-energy % not used |
| ML.ENERGY Leaderboard | Measured GPU energy per response for open models | planned | public | periodic | GPU-only energy on H100/A100; use to calibrate local estimates |
| Hugging Face AI Energy Score | Standardized energy ratings for open models by task | planned | public | periodic | Specific hardware and task set |
| MLPerf Inference | Throughput/power for hardware | planned | public results | ~2×/year | Vendor-submitted; not per-task |
| NVIDIA NVML / Apple powermetrics / Intel RAPL | Direct power telemetry | integrated via CodeCarbon | local | real time | Device-level; excludes facility overheads |
| AWS PUE/WUE by Region and geography ✔ (2026-12-16) | Calendar-year PUE 2022–2025, WUE (withdrawal, L per IT kWh) 2024–2025; "—" = under 12 months, "N/A" = no cooling water | integrated (`data/infra/efficiency_observations.json`) | public web page; [CSV](https://sustainability.aboutamazon.com/content/dam/sustainability-marketing-site/12-the-cloud/aws-pue-wue.csv) blocked from the sandbox, so the page table was transcribed cell by cell (`data_sources/raw/`) | 20 Regions + 7 geographies; annual | Region averages, not facility or hour |
| Google data center efficiency ✔ (2026-12-16) | Quarterly and trailing-twelve-month PUE by campus, fleet TTM 1.09 | integrated | public web page | 35 campuses, 2026 Q2 | No campus WUE in this table |
| Microsoft data center efficiency ✔ (2026-12-16) | PUE and WUE (cooling + humidification, L per IT kWh) for FY24/FY25 by geography | integrated | public web page | Global, Americas, APAC, EMEA | Fully owned sites operating 12+ months only |
| AWS CloudTrail (Bedrock) ✔ | `additionalEventData.inferenceRegion` for cross-Region requests; Bedrock runtime calls are management events | integrated in code (`bedrock.py`), needs AWS credentials | AWS account | per request | Region only, never a building |
| Google "Measuring the environmental impact of delivering AI at Google scale" (arXiv 2508.15734) ✔ | 0.24 Wh / 0.26 mL median Gemini Apps text prompt, full stack | validation only | public | Aug 2025 | Single vendor, output length not published |
| Electricity Maps | Hourly/marginal grid intensity | planned | API key (free tier limited) | hourly | Needed for temporal shifting; paid for commercial use |
| WattTime | Marginal emissions (MOER) | planned | API key | 5-minute | US-focused free signal; marginal ≠ average accounting |
| Ember | Annual/monthly generation & intensity by country | planned | CC-BY | monthly/annual | Country averages |
| EIA (Form 930, electricity prices) | US hourly balancing-authority data, retail prices | planned | public API key | hourly / monthly | US only |
| Cloud sustainability reports (Google, Microsoft, AWS) | PUE, WUE, renewable %, fleet emissions | partial (EcoLogits PUE defaults) | public PDFs | annual | Fleet averages; not per-request |
| EPA eGRID2023 ✔ | US state CO2e output rates | integrated (trace) | public, via CodeCarbon | annual | State average; not hourly or marginal |
| Anthropic data residency docs ✔ | `inference_geo` global/us; Bedrock, Vertex and Foundry region rules | integrated (trace) | public | checked 2026-12-12 | Geography, not site |
| OpenAI data residency docs ✔ | Regions with in-region processing (US, EU, JP, AU, IN) vs storage-only | integrated (trace) | public | checked 2026-12-12 | Site not disclosed |
| Public reporting on AI campuses ✔ | AWS Project Rainier (Indiana, for Anthropic), OpenAI Stargate (Abilene, Texas) | integrated as *assumed* scenarios | news / Epoch AI | ad hoc | Says capacity exists, not that a given request runs there |
| Google Gemini inference disclosure ✔ | 0.24 Wh / 0.03 g / 0.26 mL median prompt, PUE 1.09 | integrated (cross-check) | public blog + arXiv 2508.15734 | one-off (May 2025 data) | Not independently verified |
| Natural Earth via world-atlas 2.0.2 | World land outline for the map | integrated | public domain / ISC | static | 1:110m resolution |
| OpenTelemetry GenAI semantic conventions | Standard attribute names for LLM spans | integrated (`to_otel_attributes`) | Apache-2.0 | evolving spec | Naming only; exporter not configured |
| Published studies (e.g., Luccioni et al. "Power Hungry Processing"; Google's 2025 Gemini per-prompt disclosure) | Per-query energy evidence | planned for validation | papers | one-off | Different boundaries; use for cross-checks only |

## Rules
- No provider electricity use, hardware spec or data-center location is invented. Where unknown, EcoLogits' documented assumptions are used and shown as ranges.
- Every catalog price has a `price_source` URL and `price_status`.

## Free grid sources (added 2026-12-17, phase 4)
Fetched daily by `.github/workflows/monitor.yml` via `scripts/fetch_grid_data.py` into `computecarbon/data/grid/`. A failed fetch keeps the previous file and records `meta.last_attempt`.

| Source | What it provides | Factor type | Access / licence | Update |
|---|---|---|---|---|
| EIA-930 six-month bulk files | Hourly net generation by fuel for 15 US balancing authorities | production-based; operational (EIA CO2 coefficients × EPA heat rates) and lifecycle (IPCC AR5 medians), computed by us, labeled *estimated* | eia.gov, public domain, no key | hourly data, ~1 day lag |
| EPA eGRID 2023 (rev2) | State and US average output emission rates | production-based, operational, annual | epa.gov, public domain | yearly |
| Open Grid Emissions 2024 (Singularity, Zenodo) | Consumption-based hourly/annual rates per BA | consumption-based, operational | CC-BY-4.0 | yearly release |
| Ember yearly electricity data | Country generation and emissions intensity | production-based, lifecycle | CC-BY-4.0 | yearly |
| NESO Carbon Intensity API | GB half-hourly forecast and estimated actual | provider-reported estimate (not a meter reading) | CC-BY-4.0, no key | half-hourly |
