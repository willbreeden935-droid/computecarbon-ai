"""Compare routing strategies on OBSERVED benchmark outcomes (no simulated success rates).

Every model answered every task once (temperature 0), so each strategy is replayed on the
recorded outcomes: when a strategy "calls" model m on task t it receives exactly the
measured answer, tokens, latency and energy of that run.

Strategies
  frontier         always the largest model
  cheapest         always the smallest model
  complexity       rule-based complexity -> fixed model (low: smallest, medium: middle, high: largest), no escalation
  complexity+esc   as above, escalating to the largest model when the format verifier rejects the answer
  adaptive         learns success per model x category x complexity online (Thompson sampling), escalates on
                   format-verifier rejection; posteriors are updated with the graded outcome after each task
                   (in deployment: user feedback or spot-check labels)
  adaptive-oracle  same, but escalation uses the true grader (upper bound, not achievable in production)
  best-fixed       the single best model in hindsight (for reference; uses test labels)

Adaptive strategies are run over 50 random task orders; we report the mean and the 2.5-97.5 percentile range.
Energy is CodeCarbon's CPU estimate for local models (modeled); tokens, seconds and success are measured.
Writes benchmarks/strategy_results.json.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from computecarbon.adaptive import Learner, choose, complexity, format_ok  # noqa: E402
from run_benchmark import wilson  # noqa: E402


def load(rows_path: Path, tasks_path: Path):
    tasks = {t["id"]: t for t in (json.loads(x) for x in tasks_path.read_text().splitlines() if x.strip())}
    raw = json.loads(rows_path.read_text())
    rows = raw["rows"] if isinstance(raw, dict) else raw
    R = {(r["task"], r["model"]): r for r in rows}
    models = sorted({r["model"] for r in rows})
    ids = [t for t in tasks if all((t, m) in R for m in models)]
    return tasks, R, models, ids


def text_of(t: dict) -> str:
    return " ".join(t.get("steps") or [t["prompt"]])


def replay(seq, tasks, R, pick, energy):
    """pick(task_id) -> list of models tried in order (stops at first accepted or end)."""
    tot = {"ok": 0, "n": 0, "kwh": 0.0, "seconds": 0.0, "tokens": 0, "calls": 0, "escalations": 0}
    for tid in seq:
        tried = pick(tid)
        for i, m in enumerate(tried):
            r = R[(tid, m)]
            tot["kwh"] += r["kwh"] or 0
            tot["seconds"] += r["seconds"]
            tot["tokens"] += r["input_tokens"] + r["output_tokens"]
            tot["calls"] += 1
            if i:
                tot["escalations"] += 1
        tot["ok"] += bool(R[(tid, tried[-1])]["ok"])
        tot["n"] += 1
    return tot


def run(rows_path=HERE / "results_200.json", tasks_path=HERE / "tasks_200.jsonl", sizes=None, orders=50, target=0.8):
    tasks, R, models, ids = load(Path(rows_path), Path(tasks_path))
    sizes = sizes or {"smollm2-360m": 0.36, "gemma3-1b": 1.0, "qwen3-1.7b": 1.7, "llama3.2-3b": 3.2}
    models = sorted(models, key=lambda m: sizes.get(m, 99))
    small, large = models[0], models[-1]
    mid = models[len(models) // 2]
    level = {t: complexity(text_of(tasks[t]), len(tasks[t].get("steps") or [1]))[0] for t in ids}
    fixed = {"low": small, "medium": mid, "high": large}
    # mean energy per call per model, used as the routing cost
    cost = {m: sum(R[(t, m)]["kwh"] or 0 for t in ids) / len(ids) for m in models}
    # how often the format verifier catches a wrong answer (measured on the data)
    wrong = [(t, m) for t in ids for m in models if not R[(t, m)]["ok"]]
    detect = sum(not format_ok(R[k]["answer"], tasks[k[0]])[0] for k in wrong) / max(1, len(wrong))

    def accepted(t, m, oracle=False):
        return bool(R[(t, m)]["ok"]) if oracle else format_ok(R[(t, m)]["answer"], tasks[t])[0]

    def esc_chain(t, first, last, oracle=False):
        return [first] if first == last or accepted(t, first, oracle) else [first, last]

    out = {}
    base = sorted(ids)
    out["frontier"] = replay(base, tasks, R, lambda t: [large], cost)
    out["cheapest"] = replay(base, tasks, R, lambda t: [small], cost)
    out["complexity"] = replay(base, tasks, R, lambda t: [fixed[level[t]]], cost)
    out["complexity+esc"] = replay(base, tasks, R, lambda t: esc_chain(t, fixed[level[t]], large), cost)
    best_m = max(models, key=lambda m: sum(R[(t, m)]["ok"] for t in ids))
    out["best-fixed (hindsight)"] = replay(base, tasks, R, lambda t: [best_m], cost)

    def adaptive(oracle):
        runs, curves = [], []
        for seed in range(orders):
            rng = random.Random(seed)
            seq = base[:]
            rng.shuffle(seq)
            lr = Learner()
            ms = [{"id": m, "cost": cost[m]} for m in models]
            hits = []

            def pick(t):
                c = choose(lr, ms, tasks[t]["category"], level[t], target=target, detect=1.0 if oracle else detect, rng=rng)
                tried = [c["start"]]
                if c["escalate_to"] and not accepted(t, c["start"], oracle):
                    tried.append(c["escalate_to"])
                for m in tried:  # learn from graded outcomes of every model actually called
                    lr.update(m, tasks[t]["category"], level[t], bool(R[(t, m)]["ok"]))
                hits.append(bool(R[(t, tried[-1])]["ok"]))
                return tried
            runs.append(replay(seq, tasks, R, pick, cost))
            curves.append(hits)
        return runs, curves

    stats = {}
    for name in ("adaptive", "adaptive-oracle"):
        runs, curves = adaptive(name.endswith("oracle"))
        agg = {}
        for k in ("ok", "kwh", "seconds", "tokens", "calls", "escalations"):
            v = sorted(r[k] for r in runs)
            agg[k] = {"mean": sum(v) / len(v), "lo": v[int(0.025 * (len(v) - 1))], "hi": v[int(0.975 * (len(v) - 1))]}
        n = len(base)
        q = n // 4
        stats[name] = {"first_quarter_success": sum(sum(c[:q]) for c in curves) / (q * len(curves)),
                       "last_quarter_success": sum(sum(c[-q:]) for c in curves) / (q * len(curves))}
        out[name] = {**{k: agg[k]["mean"] for k in agg}, "n": n, "range": agg, **stats[name]}

    res = []
    for name, v in out.items():
        n = v["n"]
        ok = v["ok"]
        lo, hi = wilson(round(ok), n)
        res.append({"strategy": name, "n": n, "success_rate": ok / n, "success_ci95": [lo, hi],
                    "kwh": v["kwh"], "kwh_per_success": v["kwh"] / ok if ok else None, "seconds": v["seconds"],
                    "tokens": v["tokens"], "calls": v["calls"], "escalations": v["escalations"],
                    **({"range": v["range"], "first_quarter_success": v["first_quarter_success"],
                        "last_quarter_success": v["last_quarter_success"]} if "range" in v else {})})
    lv = {k: sum(1 for t in ids if level[t] == k) for k in ("low", "medium", "high")}
    meta = {"tasks": len(ids), "models": models, "sizes_b": sizes, "complexity_counts": lv, "fixed_map": fixed,
            "verifier_detection_rate": detect, "orders": orders, "target": target,
            "energy_label": "modeled (CodeCarbon CPU estimate)", "measured": ["success", "tokens", "seconds", "retries"],
            "source_rows": Path(rows_path).name}
    payload = {"meta": meta, "strategies": res}
    (HERE / "strategy_results.json").write_text(json.dumps(payload, indent=1))
    return payload


if __name__ == "__main__":
    p = run(*(sys.argv[1:3] if len(sys.argv) > 2 else []))
    for s in p["strategies"]:
        print(f"{s['strategy']:24s} success {s['success_rate']:.1%} ({s['success_ci95'][0]:.0%}-{s['success_ci95'][1]:.0%})  "
              f"kWh {s['kwh']*1000:.2f} Wh  sec {s['seconds']:.0f}  calls {s['calls']:.0f}")
    print(p["meta"])
