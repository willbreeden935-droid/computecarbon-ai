"""Does a per-category router beat single-model baselines on the published local run?

Leave-one-repeat-out: choose each category's model on two repeats (highest success, then lowest
energy per run), evaluate on the held-out repeat. Baselines: always the largest model (Llama 3.2 3B)
and always the best single model overall chosen on the same training repeats.
Writes benchmarks/routing_experiment.json. Small sample: treat as a pilot, not a result.
"""
import json
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent


def run(path=HERE / "results_local.json", largest="llama3.2-3b"):
    rows = json.loads(Path(path).read_text())["rows"]
    trials = sorted({r["trial"] for r in rows})
    out = defaultdict(lambda: {"ok": 0, "n": 0, "kwh": 0.0, "sec": 0.0})

    def pick(train, keyf):
        agg = defaultdict(lambda: [0, 0, 0.0])
        for r in train:
            a = agg[(keyf(r), r["model"])]
            a[0] += r["ok"]
            a[1] += 1
            a[2] += r["kwh"] or 0
        best = {}
        for (k, m), (ok, n, kwh) in agg.items():
            cand = (ok / n, -kwh / n)
            if k not in best or cand > best[k][0]:
                best[k] = (cand, m)
        return {k: v[1] for k, v in best.items()}

    for t in trials:
        train = [r for r in rows if r["trial"] != t]
        test = [r for r in rows if r["trial"] == t]
        by_cat = pick(train, lambda r: r["category"])
        single = pick(train, lambda r: "all")["all"]
        idx = {(r["task"], r["model"]): r for r in test}
        for task in {r["task"] for r in test}:
            cat = next(r["category"] for r in test if r["task"] == task)
            for name, m in (("category_router", by_cat[cat]), ("best_single_model", single), ("always_largest", largest)):
                r = idx[(task, m)]
                o = out[name]
                o["ok"] += r["ok"]
                o["n"] += 1
                o["kwh"] += r["kwh"] or 0
                o["sec"] += r["seconds"]
    res = {k: {**v, "success_rate": v["ok"] / v["n"], "wh_per_success": 1000 * v["kwh"] / max(1, v["ok"]),
               "sec_per_success": v["sec"] / max(1, v["ok"])} for k, v in out.items()}
    (HERE / "routing_experiment.json").write_text(json.dumps(res, indent=1))
    return res


if __name__ == "__main__":
    for k, v in run().items():
        print(f"{k:18} {v['ok']}/{v['n']} = {v['success_rate']:.0%}  {v['wh_per_success']:.4f} Wh/success  {v['sec_per_success']:.2f} s/success")
