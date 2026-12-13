# Deployment

## Website (live)
- Hosted on **GitHub Pages** from branch `main`, folder `/docs`. Public URL: https://willbreeden935-droid.github.io/computecarbon-ai/
- The site is one self-contained HTML file (`docs/index.html`) plus PWA files (`manifest.webmanifest`, `sw.js`, icons). No server, no keys.
- Build:
  ```bash
  pip install -r requirements.txt
  python scripts/export_web_data.py   # engine numbers -> web/data.json (includes benchmark results)
  python scripts/build_web.py         # inlines data into web/template.html -> docs/index.html
  ```
- Release: bump the cache name in `docs/sw.js` (e.g. `computecarbon-v4`) so returning visitors get the new version, commit, push to `main`. GitHub's "pages build and deployment" run takes about a minute.
- Work in progress goes on `dev`; merging `dev` into `main` is what updates the live site.

## Local development
```bash
python -m pytest -q tests                 # unit + browser tests (Playwright + Chromium needed for the browser ones)
ruff check computecarbon benchmarks scripts tests
python -m http.server -d docs 8000        # open http://localhost:8000
uvicorn computecarbon.api:app --reload    # optional API at http://localhost:8000/docs
```

## Benchmark reproduction
```bash
pip install llama-cpp-python==0.3.16
bash scripts/fetch_models.sh models       # ~4.2 GB from Docker Hub, sha256-verified
python benchmarks/run_benchmark.py --backend llamacpp --trials 3 \
  --gguf smollm2-360m=models/smollm2-360m.gguf gemma3-1b=models/gemma3-1b.gguf \
         qwen3-1.7b=models/qwen3-1.7b.gguf llama3.2-3b=models/llama3.2-3b.gguf \
  --out benchmarks/results_local.json
```
On a Mac, run with `sudo` so CodeCarbon can read powermetrics; the energy label then becomes measured.

## Continuous integration
`.github/workflows/ci.yml` runs ruff, unit tests and browser tests on pushes to `main` and `dev`.

## Operating costs (2026-12-13)
| Item | Cost | Source |
|---|---|---|
| GitHub Pages hosting (public repo) | $0 | GitHub Pages |
| GitHub Actions CI (public repo) | $0 | GitHub Actions |
| Published benchmark run | $0 (ran on a CPU-only cloud machine, about 40 minutes) | this repo |
| Lab runs on commercial APIs | Paid by whoever supplies the key. Example: 27 tasks × 3 repeats on Claude Haiku 5.5 is roughly 81 calls × ~150 input + ~60 output tokens ≈ $0.004 at $0.10/$0.50 per M tokens | catalog prices |
| Optional backend (server-side routing) | $0 (Render free instance, sleeps when idle) or $7/month (Render's smallest paid web service) | [render.com/pricing](https://render.com/pricing) |

## Maintenance
- Re-verify prices monthly on the official pages listed in `computecarbon/data/catalog.json` and update `last_verified`.
- Re-run the benchmark when models or tasks change; keep old results files for comparison.
- Run `python -m computecarbon.registry_sources --openrouter` from a normal computer to refresh reseller metadata.
