"""Uncertainty propagation and sensitivity analysis for one AI task's footprint.

Model (per task):
    decode IT energy   = EcoLogits 0.12 generation formula (GPU + server share) for `output_tokens`
    prefill IT energy  = prefill_ratio x decode energy per token x input_tokens
                         (EcoLogits 0.12 leaves prefill out; we add it as an explicit, uncertain term)
    facility energy    = (decode + prefill) x PUE           (PUE applied once)
    emissions          = facility energy x grid factor

Inputs are sampled independently from uniform ranges (we do not claim to know their shapes).
Outputs: percentiles from Monte Carlo, a one-at-a-time tornado (each input at its low/high with
the rest at their midpoints) and Spearman rank correlations of each input with the result.

prefill_ratio range: 0.01 (assumed, GPU prefill is parallel and compute-bound) to 0.11 (measured
on this project's CPU runs: llama.cpp time per prompt token / time per generated token was 0.100
for Qwen3 1.7B and 0.112 for Llama 3.2 3B; time is a proxy for energy at constant power).
"""
from __future__ import annotations

import json
import random
from pathlib import Path

from .trace import _one

PREFILL_EVIDENCE = {"qwen3-1.7b": 0.1004, "llama3.2-3b": 0.1115,
                    "how": "llama.cpp 0.3.16 on 4 CPU cores: 1,200-token prefill vs 64-token greedy decode, seconds per token",
                    "label": "measured (timing); energy ratio assumes constant power"}


def _it_kwh(active_b: float, total_b: float, out_tokens: float) -> float:
    a = {"tps": None, "ttft": None}
    return _one(active_b, total_b, max(1, int(out_tokens)), a, 1.0, 0, 0, 0)["it_kwh"]


def evaluate(p: dict) -> dict:
    dec = _it_kwh(p["active_b"], p.get("total_b", p["active_b"]), p["output_tokens"])
    per_tok = dec / max(1, p["output_tokens"])
    pre = p["prefill_ratio"] * per_tok * p["input_tokens"]
    fac = (dec + pre) * p["pue"]
    return {"facility_kwh": fac, "kg_co2e": fac * p["grid_kg_per_kwh"], "prefill_share": pre / (dec + pre) if dec + pre else 0.0}


DEFAULT_RANGES = {
    "active_b": (50.0, 90.0),          # model size is rarely disclosed: wide range
    "output_tokens": (250.0, 1000.0),
    "input_tokens": (1000.0, 4000.0),
    "prefill_ratio": (0.01, 0.11),
    "pue": (1.1, 1.6),
    "grid_kg_per_kwh": (0.25, 0.45),
}


def monte_carlo(ranges: dict | None = None, n: int = 5000, seed: int = 2026, metric: str = "kg_co2e") -> dict:
    ranges = {**DEFAULT_RANGES, **(ranges or {})}
    rng = random.Random(seed)
    keys = list(ranges)
    xs = {k: [] for k in keys}
    ys = []
    for _ in range(n):
        p = {k: rng.uniform(*ranges[k]) for k in keys}
        for k in keys:
            xs[k].append(p[k])
        ys.append(evaluate(p)[metric])
    s = sorted(ys)
    pct = {q: s[int(q / 100 * (n - 1))] for q in (2.5, 5, 25, 50, 75, 95, 97.5)}
    mid = {k: sum(v) / 2 for k, v in ranges.items()}
    base = evaluate(mid)[metric]
    tornado = []
    for k in keys:
        lo = evaluate({**mid, k: ranges[k][0]})[metric]
        hi = evaluate({**mid, k: ranges[k][1]})[metric]
        tornado.append({"input": k, "range": list(ranges[k]), "result_at_low": lo, "result_at_high": hi, "swing": abs(hi - lo)})
    tornado.sort(key=lambda t: -t["swing"])
    ry = _ranks(ys)
    spearman = {k: _corr(_ranks(xs[k]), ry) for k in keys}
    return {"metric": metric, "n": n, "seed": seed, "ranges": ranges, "central": base, "percentiles": pct,
            "tornado": tornado, "spearman": spearman, "prefill_evidence": PREFILL_EVIDENCE,
            "note": "Uniform, independent input ranges; the spread shows how much the answer depends on unknowns, not a probability of truth."}


def _ranks(v: list[float]) -> list[float]:
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    for rank, i in enumerate(order):
        r[i] = float(rank)
    return r


def _corr(a: list[float], b: list[float]) -> float:
    n = len(a)
    ma, mb = sum(a) / n, sum(b) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    va = sum((x - ma) ** 2 for x in a) ** 0.5
    vb = sum((y - mb) ** 2 for y in b) ** 0.5
    return cov / (va * vb) if va and vb else 0.0


CASES = {
    "large-open-model-chat": {"label": "Chat answer from a large open model (50-90B), self-hosted or cloud", "ranges": {}},
    "small-model-short-task": {"label": "Short task on a small model (3-9B)",
                               "ranges": {"active_b": (3.0, 9.0), "output_tokens": (50.0, 300.0), "input_tokens": (200.0, 1500.0)}},
}


def run_cases(out: Path | None = None) -> dict:
    res = {k: {"label": c["label"], **monte_carlo(c["ranges"])} for k, c in CASES.items()}
    if out:
        out.write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    import sys
    r = run_cases(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    for k, v in r.items():
        print(k, "median", v["percentiles"][50], "95% range", v["percentiles"][2.5], v["percentiles"][97.5])
        for t in v["tornado"]:
            print("   ", t["input"], round(t["result_at_low"], 6), round(t["result_at_high"], 6))
