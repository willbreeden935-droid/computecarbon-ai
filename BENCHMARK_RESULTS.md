# Benchmark results

**Status: no benchmark has been run yet.** This session's cloud sandbox cannot download model weights (Hugging Face and the Ollama registry are blocked) and has no GPU or power meter, so any numbers here would be fabricated. None are reported.

## What exists
- `benchmarks/tasks.jsonl`: 13 ground-truth tasks across math, carbon accounting, finance, spreadsheet, email, RAG and coding (coding graded by executing unit tests).
- `benchmarks/run_benchmark.py`: runs each model × task × trial through Ollama, measures energy with CodeCarbon, grades objectively, writes `benchmarks/results.json` and `BENCHMARK_RESULTS_RUN.md`.
- The harness and graders are unit-tested with a fake backend (`tests/test_core.py`).

## Next run (recommended)
On a MacBook (Apple Silicon, 16 GB+): 5–8 quantized open models (e.g., Gemma, Qwen, Llama, Mistral families in 4-bit), 3 trials each, `sudo` for powermetrics, a 60-second idle baseline before each model. Record hardware, OS, Ollama version and quantization. Expand the task set to ~100 items before drawing conclusions.
