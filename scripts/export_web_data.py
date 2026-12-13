"""Export engine outputs to web/data.json so the website uses the same numbers as the Python engine."""
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from computecarbon.estimator import catalog, linear_coefficients, grid_mixes
from computecarbon.router import _latency, compare_strategies
from computecarbon.estimator import estimate_call
from computecarbon.carbon import cloud_regions, COUNTRY_NAMES
from computecarbon import monitor
import ecologits
import codecarbon
from computecarbon.trace import locations, _arch

cat = catalog()
models = []
for m in cat["models"]:
    est = estimate_call(m["id"], 0, 1000)
    tps_lat = _latency(estimate_call(m["id"], 0, 1000), m["id"]), _latency(estimate_call(m["id"], 0, 2000), m["id"])
    models.append({**m, "coef": linear_coefficients(m["id"]),
                   "lat_a": 2 * tps_lat[0] - tps_lat[1], "lat_b": (tps_lat[1] - tps_lat[0]) / 1000})
mixes = grid_mixes()
zones = [{"zone": z, "name": n, "kg_per_kwh": mixes[z]["gwp"]} for z, n in COUNTRY_NAMES.items() if z in mixes]
arch = {m["id"]: _arch(m["id"]) for m in cat["models"]}
land = json.loads(Path("/tmp/land.json").read_text()) if Path("/tmp/land.json").exists() else json.loads((ROOT / "web" / "land.json").read_text())
(ROOT / "web" / "land.json").write_text(json.dumps(land))
bres = json.loads((ROOT / "benchmarks" / "results_local.json").read_text())
bmods = json.loads((ROOT / "benchmarks" / "local_models.json").read_text())["models"]
bench = {k: v for k, v in bres.items() if k != "rows"}
bench["rows"] = [{**r, "answer": r["answer"][:240]} for r in bres["rows"]]
bench["models"] = bmods
bench["routing"] = json.loads((ROOT / "benchmarks" / "routing_experiment.json").read_text())
btasks = [json.loads(l) for l in (ROOT / "benchmarks" / "tasks.jsonl").read_text().splitlines() if l.strip()]
data = {"bench": bench, "btasks": btasks, "arch": arch, "loc": locations(), "land": land,
        "generated": "2026-12-13", "prices_checked": cat["prices_checked"], "models": models,
        "task_types": cat["task_types"], "zones": sorted(zones, key=lambda z: z["kg_per_kwh"]),
        "cloud_regions": cloud_regions(),
        "monitor": monitor.run_all(write=False),
        "strategies": compare_strategies({t["id"]: 100 for t in cat["task_types"]}),
        "versions": {"ecologits": ecologits.__version__, "codecarbon": codecarbon.__version__}}
(ROOT / "web" / "data.json").write_text(json.dumps(data, separators=(",", ":")))
print("wrote web/data.json", len(json.dumps(data)) // 1024, "KB")
