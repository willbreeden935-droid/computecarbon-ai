"""Reproducible benchmark of open-weight models on completed business tasks.

Runs on a laptop with Ollama (https://ollama.com). For each model x task x trial:
  * sends the prompt to the local Ollama server,
  * measures energy with CodeCarbon (on Apple Silicon it uses powermetrics when
    run with sudo; otherwise CodeCarbon falls back to a TDP-based estimate, which
    we label 'modeled' not 'measured'),
  * grades the answer against ground truth (no LLM grades itself),
  * writes results.json + BENCHMARK_RESULTS.md.

Usage:  python benchmarks/run_benchmark.py --models gemma4:e4b ministral-3:8b --trials 3
Map Ollama tags to catalog ids with --map gemma4:e4b=gemma-4-26b-a4b
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent


def ollama_generate(model: str, prompt: str, host: str = "http://localhost:11434") -> dict:
    req = urllib.request.Request(f"{host}/api/generate", method="POST",
                                 data=json.dumps({"model": model, "prompt": prompt, "stream": False,
                                                  "options": {"temperature": 0}}).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read())
    return {"text": d.get("response", ""), "input_tokens": d.get("prompt_eval_count", 0),
            "output_tokens": d.get("eval_count", 0)}


def grade(task: dict, text: str) -> bool:
    g, a = task["grader"], task["answer"]
    if g == "number":
        nums = re.findall(r"-?\d[\d,]*\.?\d*", text)
        if not nums:
            return False
        v = float(nums[-1].replace(",", ""))
        return abs(v - a) <= task.get("tol", 0)
    if g == "regex":
        return re.search(a, text.strip()) is not None
    if g == "contains_all":
        return all(s.lower() in text.lower() for s in a)
    if g == "python_tests":
        m = re.search(r"```(?:python)?\n(.*?)```", text, re.S)
        code = (m.group(1) if m else text) + "\n" + a + "\n"
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
            f.write(code)
        try:
            return subprocess.run([sys.executable, "-I", f.name], capture_output=True, timeout=20).returncode == 0
        except subprocess.TimeoutExpired:
            return False
    raise ValueError(g)


def measure(fn):
    """Return (result, kwh, status, seconds)."""
    try:
        from codecarbon import OfflineEmissionsTracker
        tr = OfflineEmissionsTracker(country_iso_code="USA", log_level="error", output_methods=[],
                                     measure_power_secs=1)
        tr.start()
        t0 = time.time()
        out = fn()
        sec = time.time() - t0
        tr.stop()
        d = tr.final_emissions_data
        kwh = d.energy_consumed
        cpu_method = getattr(d, "tracking_mode", "")
        status = "measured" if "powermetrics" in str(tr._conf).lower() or d.gpu_energy else "modeled"
        return out, kwh, status, sec
    except Exception as e:  # CodeCarbon unavailable
        t0 = time.time()
        out = fn()
        return out, None, f"unavailable ({type(e).__name__})", time.time() - t0


def run(models: list[str], trials: int, mapping: dict[str, str], backend=ollama_generate) -> dict:
    tasks = [json.loads(l) for l in (HERE / "tasks.jsonl").read_text().splitlines() if l.strip()]
    rows = []
    for m in models:
        for t in tasks:
            for k in range(trials):
                out, kwh, status, sec = measure(lambda: backend(m, t["prompt"]))
                rows.append({"model": m, "model_id": mapping.get(m, m), "task": t["id"], "task_type": t["task_type"],
                             "trial": k, "ok": grade(t, out["text"]), "kwh": kwh, "energy_status": status,
                             "seconds": sec, "input_tokens": out["input_tokens"], "output_tokens": out["output_tokens"]})
    summary = []
    for (mid, tt) in sorted({(r["model_id"], r["task_type"]) for r in rows}):
        sub = [r for r in rows if r["model_id"] == mid and r["task_type"] == tt]
        kwhs = [r["kwh"] for r in sub if r["kwh"] is not None]
        succ = sum(r["ok"] for r in sub)
        summary.append({"model_id": mid, "task_type": tt, "n": len(sub), "success_rate": succ / len(sub),
                        "kwh_mean": statistics.mean(kwhs) if kwhs else None,
                        "kwh_per_success": (sum(kwhs) / succ) if kwhs and succ else None,
                        "seconds_mean": statistics.mean(r["seconds"] for r in sub),
                        "energy_status": sub[0]["energy_status"]})
    return {"rows": rows, "summary": summary, "trials": trials, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S")}


def write_report(res: dict, path: Path):
    lines = ["# Benchmark results", "", f"Run at {res['timestamp']}, {res['trials']} trials per task.", "",
             "| Model | Task type | n | Success | kWh/task | kWh per success | Seconds | Energy status |",
             "|---|---|---|---|---|---|---|---|"]
    for s in res["summary"]:
        f = lambda v: "n/a" if v is None else f"{v:.6f}"
        lines.append(f"| {s['model_id']} | {s['task_type']} | {s['n']} | {s['success_rate']:.0%} | {f(s['kwh_mean'])} "
                     f"| {f(s['kwh_per_success'])} | {s['seconds_mean']:.1f} | {s['energy_status']} |")
    path.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", required=True)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--map", nargs="*", default=[])
    a = ap.parse_args()
    res = run(a.models, a.trials, dict(x.split("=", 1) for x in a.map))
    (HERE / "results.json").write_text(json.dumps(res, indent=1))
    write_report(res, HERE.parent / "BENCHMARK_RESULTS_RUN.md")
    print(f"Wrote {HERE/'results.json'}. The router now uses these success rates.")
