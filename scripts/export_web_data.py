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
# ---- location-aware layer (attribution + PUE/WUE evidence), precomputed so the static site needs no server
from computecarbon import attribution, infra  # noqa: E402


def _att(dep, region=None, zone=None):
    a = attribution.attribute(dep, region=region, zone=zone)
    w = a.get("wue") or {}
    return {"level": a["level"], "status": a.get("status_text"), "pending": a["verification_pending"],
            "pue": [a["pue"].low, a["pue"].central, a["pue"].high],
            "pue_note": (a.get("pue_evidence") or {}).get("note"),
            "pue_src": (a.get("pue_evidence") or {}).get("source_id"),
            "grid": [a["grid"].low, a["grid"].central, a["grid"].high],
            "grid_src": sorted({g["source"] for g in a["grid_evidence"] if g.get("source")}),
            "wue": {k: w.get(k) for k in ("status", "value", "range", "water_type", "period", "scope_used", "note", "unit")} if w else None,
            "gen": a.get("gen_water"),
            "regions": [r.get("region_code") or r.get("grid_zone") for r in a["regions"]]}


ZONES = ["US-VA", "US-OH", "US-OR", "US-CA", "CAN", "BRA", "DEU", "IRL", "GBR", "FRA", "SWE", "NLD", "FIN", "BEL",
         "IND", "SGP", "AUS", "JPN", "KOR", "IDN", "ZAF", "CHN", "USA", "WOR"]
pre = {}
for k, d in attribution.DEPLOYMENTS.items():
    if d["region_from"] == "user":
        for r in infra.AWS_REGIONS:
            pre[f"{k}|{r}"] = _att(k, region=r)
    elif d["region_from"] == "user_zone":
        for z in ZONES:
            pre[f"{k}|{z}"] = _att(k, zone=z)
    else:
        pre[k] = _att(k)
ll = {"rules": json.loads((ROOT / "computecarbon" / "data" / "task_rules.json").read_text()),
      "deployments": {k: {"label": d["label"], "level": d["level"], "text": attribution.LEVELS[d["level"]], "note": d["note"],
                          "doc": d["doc"], "verifiable": d["verifiable"],
                          "needs": "region" if d["region_from"] == "user" else "zone" if d["region_from"] == "user_zone" else None}
                      for k, d in attribution.DEPLOYMENTS.items()},
      "paths": attribution.PROVIDER_PATHS, "pre": pre,
      "aws": [[r, v[0]] for r, v in infra.AWS_REGIONS.items()],
      "zones": [[z, infra.grid_factor(z)["kg_per_kwh"]] for z in ZONES],
      "obs_version": infra.observations()["version"],
      "sources": {k: {"publisher": v["publisher"], "url": v["url"]} for k, v in infra.observations()["sources"].items()}}
data["ll"] = ll
data["generated"] = "2026-12-17"
from computecarbon import dukegpt as _dg  # noqa: E402
from computecarbon.grid_data import load_cache as _lc  # noqa: E402
_eg = _lc("egrid_states") or {}
_grid = [{"code": k, "name": v.get("name", k), "kg": v["kg_co2e_per_kwh"], "src": "EPA eGRID " + str(_eg.get("year", ""))}
         for k, v in sorted((_eg.get("states") or {}).items())]
_have = {g["code"] for g in _grid}
_grid += [{"code": z.replace("US-", ""), "name": z, "kg": kg, "src": "EcoLogits/eGRID annual"} for z, kg in
          [(z, infra.grid_factor(z)["kg_per_kwh"]) for z in ZONES] if kg and z.replace("US-", "") not in _have]
data["dukegpt"] = {"public_facts": _dg.PUBLIC_FACTS, "data_request": _dg.DATA_REQUEST, "grid": _grid,
                   "columns": ["timestamp", "model", "input_tokens", "output_tokens", "cached_tokens", "reasoning_tokens", "requests",
                               "department", "task_category", "inference_region", "hosting", "hardware", "energy_wh", "cost_usd",
                               "status", "task_id", "attempt"]}
_sens = ROOT / "benchmarks" / "sensitivity.json"
data["sensitivity"] = json.loads(_sens.read_text()) if _sens.exists() else None
_g = {}
for _n in ("neso", "eia930", "egrid_states", "ember", "oge"):
    _c = _lc(_n)
    if not _c:
        continue
    if _n == "eia930":  # slim: per BA latest hour, 7-day stats, last 12 monthly values
        bas = {}
        for ba, ser in _c["hourly_last_7_days"]["operational"].items():
            g7 = [x["g"] for x in ser]
            lc = _c["hourly_last_7_days"]["lifecycle"].get(ba, [{}])[-1]
            mon = _c["monthly"].get(ba, {})
            bas[ba] = {"latest": ser[-1], "lc_latest": lc, "mean7": round(sum(g7) / len(g7), 1), "min7": min(g7), "max7": max(g7),
                       "spark": [x["g"] for x in ser][::3],
                       "monthly": {m: v["operational"].get("g_per_kwh") for m, v in list(mon.items())[-12:]},
                       "mix": (list(mon.values())[-1]["operational"].get("mix_share") if mon else None)}
        _c = {"meta": _c["meta"], "bas": bas}
    if _n == "ember":
        _keep = set(ZONES) | {"USA", "GBR", "FRA", "DEU", "IND", "CHN", "CAN", "BRA", "SWE", "NOR", "POL", "ZAF", "AUS", "JPN"}
        _c = {"meta": _c["meta"], "countries": {k: v for k, v in _c["countries"].items() if k in _keep}}
    _g[_n] = _c
data["grid"] = _g
data["tokcal"] = json.loads((ROOT / "computecarbon" / "data" / "token_calibration.json").read_text())
_ul = ROOT / "docs" / "update_log.json"
data["update_log"] = {**json.loads(_ul.read_text()), "last_state": None} if _ul.exists() else None

# ---- research dashboard: 200-task run + strategy comparison + downloads (docs/research/)
R200, STRAT = ROOT / "benchmarks" / "results_200.json", ROOT / "benchmarks" / "strategy_results.json"
if R200.exists() and STRAT.exists():
    import csv
    import hashlib
    import io
    import shutil
    r2 = json.loads(R200.read_text())
    out_dir = ROOT / "docs" / "research"
    out_dir.mkdir(exist_ok=True)
    shutil.copy(ROOT / "benchmarks" / "tasks_200.jsonl", out_dir / "tasks_200.jsonl")
    shutil.copy(STRAT, out_dir / "strategy_results.json")
    SPLIT = ROOT / "benchmarks" / "split_results.json"
    if SPLIT.exists():
        shutil.copy(SPLIT, out_dir / "split_results.json")
    (out_dir / "results_200.json").write_text(json.dumps(r2, indent=1))
    cols = ["model", "model_version", "task", "category", "task_type", "trial", "ok", "quality", "retries", "attempts",
            "input_tokens", "output_tokens", "seconds", "kwh", "kg_co2e", "timestamp"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    w.writerows(r2["rows"])
    (out_dir / "runs_200.csv").write_text(buf.getvalue())
    files = {f.name: {"bytes": f.stat().st_size, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()[:16]}
             for f in sorted(out_dir.iterdir())}
    by = {}
    for row in r2["rows"]:
        k = (row["model"], row["category"])
        a = by.setdefault(k, [0, 0])
        a[0] += int(bool(row["ok"]))
        a[1] += 1
    data["research"] = {
        "strategy": json.loads(STRAT.read_text()),
        "summary": [x for x in r2["summary"] if x.get("category") in (None, "all")] or r2["summary"],
        "matrix": [[m, c, s, n] for (m, c), (s, n) in sorted(by.items())],
        "run": {k: r2.get(k) for k in ("timestamp", "backend", "trials", "temperature", "n_tasks", "energy_method",
                                       "grid_kg_per_kwh", "max_tokens", "max_retries", "environment", "task_file")},
        "models": bmods, "files": files,
        "split": json.loads((ROOT / "benchmarks" / "split_results.json").read_text()) if (ROOT / "benchmarks" / "split_results.json").exists() else None}
_mac = ROOT / "benchmarks" / "mac" / "results_mac_summary.json"
if _mac.exists():
    data["research"]["mac"] = json.loads(_mac.read_text())
    (ROOT / "docs" / "research" / "results_mac_summary.json").write_text(_mac.read_text())
_ext = ROOT / "extension" / "src" / "data" / "bundle.json"
if _ext.exists():
    data["ext"] = json.loads(_ext.read_text())
    _zip = ROOT / "docs" / "extension" / "computecarbon-extension-0.3.0.zip"
    data["ext_zip"] = f"{_zip.stat().st_size / 1e6:.1f} MB" if _zip.exists() else None
data["competitors"] = json.loads((ROOT / "computecarbon" / "data" / "competitors.json").read_text())
from computecarbon import clean_energy  # noqa: E402
_e930 = ROOT / "computecarbon" / "data" / "grid" / "eia930.json"
if _e930.exists():
    _ec = json.loads(_e930.read_text())
    data["clean"] = {"patterns": {ba: clean_energy.hourly_pattern(ba, _ec) for ba in _ec["hourly_last_7_days"]["operational"]},
                     "equiv": clean_energy.EQUIV, "epa": clean_energy.EPA_SOURCE}
    _r2 = ROOT / "benchmarks" / "results_200.json"
    if _r2.exists():
        _bc: dict = {}
        for _x in json.loads(_r2.read_text())["rows"]:
            _k = _bc.setdefault(_x["category"], {}).setdefault(_x["model"], [0, 0])
            _k[0] += bool(_x["ok"])
            _k[1] += 1
        data["clean"]["bench_by_cat"] = _bc
_dc = ROOT / "computecarbon" / "data" / "infra" / "datacenters.json"
if _dc.exists():
    _d = json.loads(_dc.read_text())
    _src = {v["id"]: {"publisher": v["publisher"], "url": v["url"]} for v in _d["sources"].values()}
    data["dc"] = {"version": _d["version"], "levels": _d["levels"], "rules": _d["rules"], "map_source": _d["map_source"],
                  "sources": _src, "processing": _d["processing"],
                  "sites": [{k: s.get(k) for k in ("id", "provider", "kind", "name", "region_code", "country", "facilities", "pue", "wue",
                                                   "wue_note", "pue_note", "geography_pue", "kg_per_kwh", "grid_source", "map",
                                                   "location_meaning")} for s in _d["sites"]]}
(ROOT / "web" / "data.json").write_text(json.dumps(data, separators=(",", ":")))
print("wrote web/data.json", len(json.dumps(data)) // 1024, "KB")
