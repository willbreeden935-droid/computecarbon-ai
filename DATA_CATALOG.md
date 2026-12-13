# Data catalog

Every dataset the platform uses, where it comes from, how fresh it is, and how its numbers are labeled. Labels: **measured**, **provider-reported**, **modeled**, **assumed**, **synthetic** (example data), **unavailable**.

| Dataset | File | Source | License | Refresh | Label | Notes |
|---|---|---|---|---|---|---|
| Model registry (prices, cached prices, context, modalities, reasoning billing) | `computecarbon/data/catalog.json` | Official pricing pages: Anthropic, OpenAI, Google AI Studio, Mistral, DeepSeek (URLs per model) | Facts copied with source links | Monthly, and when the monitor flags a change; `last_verified` per model | provider-reported, or assumed where a page was ambiguous (GPT-6 Luna, GPT-6.2 Astra, DeepSeek Flash) | `capability_tier` is our assumption, overridden by benchmark results |
| Model architecture and energy coefficients | EcoLogits 0.12.0 package (`ecologits/data/models.json`) | [EcoLogits](https://ecologits.ai/) | MPL-2.0 | On package upgrade | modeled | Closed-model parameter counts are EcoLogits estimates; never shown as facts |
| Data-center PUE / WUE defaults per provider | EcoLogits | Provider sustainability reports as compiled by EcoLogits | MPL-2.0 | On package upgrade | provider-reported (as compiled) | Applied once |
| Country electricity mixes | EcoLogits | ADEME Base Empreinte and others via EcoLogits | MPL-2.0 | Yearly | modeled (annual average) | Location-based only |
| US state grid factors | `computecarbon/data/locations.json` | EPA eGRID2023 via CodeCarbon 3.3.3 | Public domain (EPA) | Yearly | provider-reported (EPA) | lbs/MWh × 0.000453592 = kg/kWh |
| Google Cloud region carbon | CodeCarbon `impact.csv` | Google Cloud region data | Apache-2.0 (CodeCarbon) | Yearly | provider-reported | 40 regions |
| Request routes and possible data-center sites | `computecarbon/data/locations.json` | Provider data-residency docs, Mistral regional inference docs, DeepSeek privacy policy, press on Project Rainier and Stargate (URLs in file) | Facts with links | When providers change docs | verified (user-selected region) / provider-reported (country) / assumed (site) | Equal-weight splits are assumptions |
| World land outline (map) | `web/land.json` | Natural Earth 110m via world-atlas 2.0.2 | Public domain | Static | n/a | Pre-projected |
| Benchmark tasks | `benchmarks/tasks.jsonl` | Written for this project with known correct answers | MIT (project) | When tasks are added | n/a | 30 tasks, 10 categories, deterministic graders |
| Benchmark runs (published) | `benchmarks/results_local.json` | Our run, 2026-12-13, llama-cpp-python on a 4-core cloud CPU | MIT (project) | Per run | quality **measured**; energy **modeled** (CodeCarbon CPU estimate, no hardware counters); time **measured** | Every row has model file digest and timestamp |
| Benchmarked open models | `benchmarks/local_models.json` | Docker Hub `ai/` namespace (sha256-verified) | Apache-2.0 (SmolLM2, Qwen3), Gemma Terms, Llama 3.2 Community License | Per run | n/a | Weights not redistributed |
| Your Lab runs | Browser localStorage (`cc-lab-live`) | Your own API calls | Yours | Each run | quality measured; cost from list prices; energy modeled (EcoLogits) | Keys are never stored |
| OpenRouter model list (optional) | `computecarbon/data/external_registry.json` | openrouter.ai/api/v1/models | OpenRouter terms | On demand | reseller-listed | Never mixed with direct prices |
| Hugging Face model metadata (optional) | same file | huggingface.co/api/models | Per model card | On demand | self-reported by uploader | |
| Example portfolios, credit pools, teams, workflows | inline in `web/template.html` | Made up for illustration | n/a | n/a | **synthetic** | Labeled on each page |
| Task token counts and difficulty | `catalog.json` → `task_types` | Our assumptions | n/a | Replace with telemetry | assumed | Lab provides observed token counts for small models |

## Validation
- Unit tests check unit conversions (eGRID lbs→kg), price math, EcoLogits parity of the tracer, grader behavior, Wilson intervals and the Pareto filter.
- The registry normalizers convert OpenRouter's per-token string prices to per-million numbers and drop OpenRouter's "-1" (variable) prices.
- Not yet: schema validation with Pandera/pydantic for all files (ROADMAP item 3).
