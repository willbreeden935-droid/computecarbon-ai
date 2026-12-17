# Phase 4 audit: zero-cost validation (2026-12-17)

Constraint for this phase: no paid APIs, credits, hosting or subscriptions. Everything below runs on free public data, open-source tools, GitHub Actions free minutes, GitHub Pages, or the owner's own Mac.

## What existed before this phase
Location-aware engine, evidence levels L1–L4, PUE/WUE database, Trace, credits and meters, "Calculate what I already used", 200-task benchmark (800 local runs), adaptive router experiment, routing/grid/enterprise APIs (charges blocked unless `COMPUTECARBON_ALLOW_CHARGES=1`), daily monitor. Nothing was redesigned; phase 4 extends these.

## Gaps found and the zero-cost fixes (priority order)
| # | Gap | Fix in this phase | Status |
|---|---|---|---|
| 1 | Router was tuned and scored on the same 200 tasks (optimistic) | `benchmarks/split_experiment.py`: 50 stratified 50/50 train/eval splits; policy learned on train only | done |
| 2 | Grid carbon came from annual averages only | `computecarbon/grid_data.py` + `scripts/fetch_grid_data.py`: EIA-930 hourly mix for 15 US balancing authorities, eGRID 2023 states, Open Grid Emissions 2024 (consumption-based), Ember 2025 yearly, NESO GB forecast | done (fetched by GitHub Actions; the sandbox cannot reach these hosts) |
| 3 | Emission-factor types were not distinguished | Method page table: production vs consumption, average vs marginal, operational vs lifecycle; every number labeled | done |
| 4 | Token counts were chars/4 for every model | `computecarbon/tokens.py`: tiktoken / HF tokenizers / GGUF vocab when available, else calibrated per-family ratio with p10–p90 range; browser bundles o200k (js-tiktoken, MIT) for exact OpenAI counts | done |
| 5 | Provider-reported vs estimated tokens, cached/reasoning tokens, failed attempts | `TokenUsage.from_provider`, `completed_task_tokens` (unknown stays unknown) | done |
| 6 | No uncertainty propagation | `computecarbon/uncertainty.py`: Monte Carlo (n=5000), tornado sensitivity, shown on Method page | done |
| 7 | Prefill energy ignored (EcoLogits 0.12 is output-only) | Measured CPU prefill:decode time ratio (0.10–0.11) documented; full measured split comes from the Mac run | done: measured 2.4–4.4% on M1 |
| 8 | No measured energy on Apple Silicon | `benchmarks/power.py` (macmon or powermetrics, idle baseline subtracted), `scripts/mac_benchmark.sh`, `scripts/hardware_profile.py` | done: 800 measured runs, Research page |
| 9 | No institutional (DukeGPT) view | DukeGPT Intelligence page + `computecarbon/dukegpt.py`: imports anonymized usage CSV in the browser, marks unknowns, 12-item data request checklist; example file is clearly SYNTHETIC | done (no real Duke data used) |
| 10 | Data freshness invisible | Freshness tiles on Regions page; `monitor.py` flags stale grid sources; daily Actions refresh commits new data | done |
| 11 | PUE double counting risk | Rule kept and documented: EcoLogits/facility estimates already include PUE; local measurements are IT-only and labeled so | done |

## Blockers that need the owner (none required for the site to work)
- **EIA API key** (free registration) for API v2 queries; current path uses no-key bulk files.
- **Singularity academic API**: application pending approval; Open Grid Emissions bulk files used instead.
- **WattTime account** (free tier) for marginal signals; without it the site shows average factors only.
- **DukeGPT usage data**: needs Duke OIT data request (and IRB if per-user data); nothing about DukeGPT infrastructure is assumed.
- **Full-system energy**: macmon/powermetrics cover the SoC package only; a wall-plug meter (~$20, owner's choice) would add display, SSD and PSU losses.
- **sudo** on the Mac only if macmon is unavailable (powermetrics fallback).

## Tests
123 tests pass (unit, API and Playwright end-to-end on every page including DukeGPT); ruff clean.
