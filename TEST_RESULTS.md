# Test results

Run 2026-12-13 on the `dev` branch (Python 3.13, Chromium via Playwright).

| Suite | Command | Result |
|---|---|---|
| Lint | `ruff check computecarbon benchmarks scripts tests` | All checks passed |
| Unit tests | `python -m pytest -q tests/test_core.py` | 20 passed |
| Browser tests | `python -m pytest -q tests/test_site_e2e.py` | 26 passed |
| **Total** | `python -m pytest -q tests` | **46 passed** |

## What is covered
- Estimator: EcoLogits parity of the step-by-step tracer, price math (including Haiku long-prompt tier), unit conversions (eGRID lbs/MWh → kg/kWh).
- Router, strategies, savings, credits and meters, tracker (no prompt storage, purge), monitor, FastAPI endpoints.
- Benchmark harness with a fake backend: success rate, retry policy (re-ask once on unreadable output), Wilson interval, Pareto filter; graders for numbers, labels (hedged answers score zero), JSON fields (partial credit), word limits, executed Python tests.
- Gateway in simulation: catalog pricing, EcoLogits energy, spending limit blocks an over-budget call, simulated calls cost nothing.
- OpenRouter/Hugging Face normalizers (per-token → per-million prices, "-1" variable price dropped, labels kept).
- Routing pilot reproduces on the published results.
- Website, every page at 1280 px and 390 px: renders, has content, no horizontal overflow, no console errors (22 checks). Lab chart, scorecard and CSV download; simulated run never plots or charges; run refuses without a key; tracer shows China for DeepSeek; workflow and credit "add" buttons work.

## Not covered yet
- Real API calls (no keys in the build environment). The browser runner's request formats follow each provider's documented API but are untested against live endpoints; Mistral and DeepSeek may be blocked by browser CORS.
- Live github.io URL (the build sandbox can't reach it); tests run on the identical `docs/index.html`.
- Type checking (mypy) is not enforced yet; data-file schema validation is planned.
- Time zones/daylight saving (no time-series features yet), user permissions (no accounts), map performance under load.
