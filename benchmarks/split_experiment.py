"""Held-out comparison of routing strategies: learn on TRAIN tasks, score only on EVAL tasks.

Prevents the bias of tuning and scoring on the same tasks. For each of `splits` random
stratified splits (half of each category to train, half to eval, seeds 0..splits-1):

  frontier           always the largest model
  smallest           always the smallest model
  complexity         rule-based complexity -> small / middle / large model (no learning)
  computecarbon      quality-constrained optimization: per model x category success rates
                     learned on TRAIN only (Beta posteriors), then on EVAL pick the model with the
                     lowest expected energy whose posterior mean success >= target; if none
                     reaches it, the model with the highest posterior mean. No escalation,
                     no peeking at EVAL outcomes.

Reported on EVAL only: success (with Wilson 95% CI pooled over splits and the 2.5-97.5
percentile across splits), electricity (modeled, CodeCarbon), seconds and tokens (measured),
and API cost (not applicable for local models; shown as null).

    python benchmarks/split_experiment.py [rows.json tasks.jsonl] [--target 0.8 --splits 50]
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from computecarbon.adaptive import Beta, complexity  # noqa: E402
from run_benchmark import wilson  # noqa: E402
from strategy_experiment import load, text_of  # noqa: E402

SIZES = {"smollm2-360m": 0.36, "gemma3-1b": 1.0, "qwen3-1.7b": 1.7, "llama3.2-3b": 3.2,
         "qwen3:0.6b": 0.6, "gemma3:1b": 1.0, "qwen3:1.7b": 1.7, "llama3.2:3b": 3.2, "qwen3:4b": 4.0, "gemma3:4b": 4.3}


def split(ids, tasks, seed):
    by = defaultdict(list)
    for t in sorted(ids):
        by[tasks[t]["category"]].append(t)
    rng = random.Random(seed)
    tr, ev = [], []
    for c in sorted(by):
        xs = by[c][:]
        rng.shuffle(xs)
        h = len(xs) // 2
        tr += xs[:h]
        ev += xs[h:]
    return tr, ev


def score(ev, R, pick):
    s = {"ok": 0, "n": 0, "kwh": 0.0, "seconds": 0.0, "tokens": 0}
    for t in ev:
        m = pick(t)
        r = R[(t, m)]
        s["ok"] += bool(r["ok"])
        s["n"] += 1
        s["kwh"] += r["kwh"] or 0
        s["seconds"] += r["seconds"]
        s["tokens"] += r["input_tokens"] + r["output_tokens"]
    return s


def run(rows_path=HERE / "results_200.json", tasks_path=HERE / "tasks_200.jsonl", target=0.8, splits=50, out=HERE / "split_results.json"):
    tasks, R, models, ids = load(Path(rows_path), Path(tasks_path))
    models = sorted(models, key=lambda m: SIZES.get(m, 99))
    small, large, mid = models[0], models[-1], models[len(models) // 2]
    level = {t: complexity(text_of(tasks[t]), len(tasks[t].get("steps") or [1]))[0] for t in ids}
    fixed = {"low": small, "medium": mid, "high": large}
    names = ["frontier", "smallest", "complexity", "computecarbon"]
    per = {n: [] for n in names}
    choices = defaultdict(lambda: defaultdict(int))
    for sd in range(splits):
        tr, ev = split(ids, tasks, sd)
        energy = {m: sum(R[(t, m)]["kwh"] or 0 for t in tr) / len(tr) for m in models}
        post = {}
        for m in models:
            for c in {tasks[t]["category"] for t in tr}:
                xs = [R[(t, m)]["ok"] for t in tr if tasks[t]["category"] == c]
                post[(m, c)] = Beta(1 + sum(map(bool, xs)), 1 + len(xs) - sum(map(bool, xs)))

        def cc(t):
            c = tasks[t]["category"]
            ok = [m for m in models if post[(m, c)].mean >= target]
            m = min(ok, key=lambda m: energy[m]) if ok else max(models, key=lambda m: (post[(m, c)].mean, -energy[m]))
            choices[c][m] += 1
            return m
        picks = {"frontier": lambda t: large, "smallest": lambda t: small, "complexity": lambda t: fixed[level[t]], "computecarbon": cc}
        for n in names:
            per[n].append(score(ev, R, picks[n]))
    res = []
    for n in names:
        runs = per[n]
        ok, nn = sum(r["ok"] for r in runs), sum(r["n"] for r in runs)
        rates = sorted(r["ok"] / r["n"] for r in runs)
        kwh = sorted(r["kwh"] / r["n"] for r in runs)
        lo, hi = wilson(ok, nn)
        res.append({"strategy": n, "eval_tasks_per_split": runs[0]["n"], "splits": splits,
                    "success_rate": ok / nn, "success_ci95_pooled": [lo, hi],
                    "success_range_across_splits": [rates[int(0.025 * (len(rates) - 1))], rates[int(0.975 * (len(rates) - 1))]],
                    "kwh_per_task": sum(kwh) / len(kwh), "kwh_per_task_range": [kwh[int(0.025 * (len(kwh) - 1))], kwh[int(0.975 * (len(kwh) - 1))]],
                    "kwh_per_success": sum(r["kwh"] for r in runs) / ok if ok else None,
                    "seconds_per_task": sum(r["seconds"] for r in runs) / nn, "tokens_per_task": sum(r["tokens"] for r in runs) / nn,
                    "api_cost_usd": None, "co2e_g_per_task": sum(kwh) / len(kwh) * 384.4})
    payload = {"meta": {"design": "stratified 50/50 train/eval split by category, repeated over seeds", "splits": splits, "target": target,
                        "models": models, "fixed_map": fixed, "rows": Path(rows_path).name, "tasks": Path(tasks_path).name,
                        "energy_label": "modeled (CodeCarbon CPU estimate)", "measured": ["success", "seconds", "tokens"],
                        "co2e_note": "US annual average 0.3844 kg/kWh (Ember 2025, lifecycle) applied to modeled energy",
                        "computecarbon_choices_by_category": {c: dict(v) for c, v in choices.items()}},
               "strategies": res}
    if out:
        Path(out).write_text(json.dumps(payload, indent=1))
    return payload


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("rows", nargs="?", default=str(HERE / "results_200.json"))
    ap.add_argument("tasks", nargs="?", default=str(HERE / "tasks_200.jsonl"))
    ap.add_argument("--target", type=float, default=0.8)
    ap.add_argument("--splits", type=int, default=50)
    ap.add_argument("--out", default=str(HERE / "split_results.json"))
    a = ap.parse_args()
    p = run(a.rows, a.tasks, a.target, a.splits, a.out)
    for s in p["strategies"]:
        print(f"{s['strategy']:14s} success {s['success_rate']:.1%} (splits {s['success_range_across_splits'][0]:.0%}-"
              f"{s['success_range_across_splits'][1]:.0%})  Wh/task {s['kwh_per_task']*1000:.4f}  Wh/success {s['kwh_per_success']*1000:.4f}")
    print(p["meta"]["computecarbon_choices_by_category"])
