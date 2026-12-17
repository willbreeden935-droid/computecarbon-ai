"""Download free public grid data into computecarbon/data/grid/ (run by GitHub Actions; no keys needed).

    python scripts/fetch_grid_data.py [--only neso,eia930,egrid,ember,oge] [--force]

Each source writes <name>.json with a `meta` block: source, url, license, retrieved (UTC),
status (ok | failed: reason | skipped: fresh) and what kind of number it holds. A failed source
keeps its previous file and is flagged stale on the site; nothing is filled in by guesswork.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import sys
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from computecarbon import grid_data as gd  # noqa: E402

OUT = gd.DATA
UA = {"User-Agent": "computecarbon-ai-research (github.com/willbreeden935-droid/computecarbon-ai)"}
BAS = ["DUK", "CPLE", "PJM", "MISO", "SOCO", "TVA", "FPL", "ERCO", "SWPP", "CISO", "BPAT", "NYIS", "ISNE", "PACE", "AZPS"]
MAX_AGE = {"neso": 0.02, "eia930": 0.9, "egrid": 30, "ember": 30, "oge": 30}  # days before re-download
EGRID_URL = "https://www.epa.gov/system/files/documents/2025-06/egrid2023_data_metric_rev2.xlsx"
EMBER_URL = "https://files.ember-energy.org/public-downloads/generation/outputs/release_generation_yearly_global.csv"
OGE_RECORDS = "https://zenodo.org/api/records?communities=singularity-energy&sort=mostrecent&size=5"
NOW = dt.datetime.now(dt.timezone.utc)


def get(url: str, timeout: int = 600) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:  # noqa: S310
        return r.read()


def meta(source, url, license_, kind, status="ok", **extra):
    return {"source": source, "url": url, "license": license_, "retrieved": NOW.isoformat(timespec="seconds"),
            "status": status, "kind": kind, **extra}


def fresh(name: str) -> bool:
    old = gd.load_cache(name)
    return bool(old and old.get("meta", {}).get("status") == "ok"
                and not gd.freshness(old["meta"], MAX_AGE.get(name.split("_")[0], 1))["stale"])


def save(name: str, obj: dict):
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(obj, indent=1, sort_keys=False) + "\n")


def neso():
    url = "https://api.carbonintensity.org.uk/intensity"
    rec = gd.parse_neso(json.loads(get(url, 60)))
    day = json.loads(get(f"https://api.carbonintensity.org.uk/intensity/date/{NOW.date().isoformat()}", 60))
    series = [{"from": d["from"], "forecast": d["intensity"]["forecast"], "actual": d["intensity"]["actual"]} for d in day["data"]]
    save("neso", {"meta": meta("NESO Carbon Intensity API", url, "CC BY 4.0", "GB national average; forecast vs NESO estimate of actual"),
                  "latest": rec, "today": series})


def _eia_file_names() -> list[str]:
    y, h = NOW.year, "Jan_Jun" if NOW.month <= 6 else "Jul_Dec"
    prev = f"{y}_Jan_Jun" if h == "Jul_Dec" else f"{y - 1}_Jul_Dec"
    return [f"EIA930_BALANCE_{y}_{h}.csv", f"EIA930_BALANCE_{prev}.csv"]


def eia930():
    base = "https://www.eia.gov/electricity/gridmonitor/sixMonthFiles/"
    name = _eia_file_names()[0]
    text = get(base + name, 900).decode("utf-8", "replace")
    rows = gd.parse_eia930(text, set(BAS))
    def ts(r):
        return dt.datetime.strptime(r["utc"], "%m/%d/%Y %I:%M:%S %p")
    latest = max(ts(r) for r in rows)
    cut = latest - dt.timedelta(days=7)
    recent = [r for r in rows if ts(r) > cut]
    out = {}
    for scope in ("operational", "lifecycle"):
        ser = gd.eia930_series(recent, scope)
        out[scope] = {ba: s[-168:] for ba, s in ser.items()}
    monthly = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    for r in rows:
        m = ts(r).strftime("%Y-%m")
        for f, v in r["gen"].items():
            monthly[r["ba"]][m][f] += v
    mon = {ba: {m: {sc: gd.intensity_from_mix(g, sc) for sc in ("operational", "lifecycle")} for m, g in sorted(ms.items())}
           for ba, ms in monthly.items()}
    for ba in mon:
        for m in mon[ba]:
            for sc in mon[ba][m]:
                mon[ba][m][sc].pop("factor_source", None)
                mon[ba][m][sc].pop("method", None)
    save("eia930", {"meta": meta("U.S. EIA Hourly Electric Grid Monitor (EIA-930), six-month bulk file", base + name, "Public domain (U.S. government)",
                                 "ESTIMATED production-based average intensity from hourly net generation by fuel x documented factors",
                                 latest_hour_utc=latest.isoformat() + "Z", factor_sources=gd.FACTOR_SOURCES,
                                 note="EIA-930 data are preliminary and revised later. Imports are not traced (production-based)."),
                    "hourly_last_7_days": out, "monthly": mon})


def egrid():
    import pandas as pd
    raw = get(EGRID_URL, 600)
    x = pd.ExcelFile(io.BytesIO(raw))
    st = pd.read_excel(x, "ST23", header=1)
    sr = pd.read_excel(x, "SRL23", header=1)
    us = pd.read_excel(x, "US23", header=1)
    states = {r.PSTATABB: {"kg_co2e_per_kwh": round(r.STC2ERTA / 1000, 5), "kg_co2_per_kwh": round(r.STCO2RTA / 1000, 5)}
              for r in st.itertuples() if isinstance(r.PSTATABB, str)}
    subs = {r.SUBRGN: {"name": r.SRNAME, "kg_co2e_per_kwh": round(r.SRC2ERTA / 1000, 5), "kg_co2_per_kwh": round(r.SRCO2RTA / 1000, 5)}
            for r in sr.itertuples() if isinstance(r.SUBRGN, str)}
    save("egrid_states", {"meta": meta("EPA eGRID2023 (rev 2, metric)", EGRID_URL, "Public domain (U.S. government)",
                                       "ANNUAL AVERAGE location-based output emission rate, total output (CO2e and CO2), production-based"),
                          "year": 2023, "source": "EPA eGRID2023 state output emission rates (STC2ERTA)", "states": states,
                          "subregions": subs, "us": {"kg_co2e_per_kwh": round(float(us.USC2ERTA.iloc[0]) / 1000, 5)}})


def ember():
    text = get(EMBER_URL, 600).decode("utf-8", "replace")
    best = gd.parse_ember_yearly(text)
    save("ember", {"meta": meta("Ember yearly electricity data", EMBER_URL, "CC BY 4.0",
                                "ANNUAL country average emissions intensity, lifecycle (Ember methodology), production-based"),
                   "countries": best})


def oge():
    rec = json.loads(get(OGE_RECORDS, 60))["hits"]["hits"]
    rec = next(r for r in rec if "Open Grid Emissions" in r["metadata"]["title"])
    files = {f["key"]: f["links"]["self"] for f in rec["files"]}
    years = sorted(int(k[8:12]) for k in files if k.startswith("results_") and k[8:12].isdigit())
    # newest year that is not an early release, if the title says early release for the newest
    year = years[-1] if "early release" not in rec["metadata"]["title"].lower() else years[-2]
    url = files[f"results_{year}.zip"]
    tmp = Path("/tmp") / f"oge_{year}.zip"
    if not tmp.exists():
        tmp.write_bytes(get(url, 1800))
    z = zipfile.ZipFile(tmp)
    annual, monthly = {}, {}
    for ba in BAS:
        for kind in ("annual", "hourly"):
            path = f"carbon_accounting/{kind}/metric_units/{ba}.csv"
            if path not in z.namelist():
                continue
            rows = list(csv.DictReader(io.TextIOWrapper(z.open(path), encoding="utf-8")))
            cols = [c for c in rows[0] if "rate" in c and "co2e" in c and "for_electricity_adjusted" in c]
            if kind == "annual":
                annual[ba] = {c: _f(rows[0][c]) for c in cols}
                annual[ba]["_columns_used"] = cols
            else:
                tcol = next((c for c in rows[0] if "datetime_utc" in c), None)
                agg = defaultdict(lambda: defaultdict(list))
                for r in rows:
                    m = (r.get(tcol) or "")[:7]
                    for c in cols:
                        v = _f(r[c])
                        if v is not None:
                            agg[m][c].append(v)
                monthly[ba] = {m: {c: round(sum(v) / len(v), 2) for c, v in cs.items()} for m, cs in sorted(agg.items())}
    save("oge", {"meta": meta("Open Grid Emissions (Singularity Energy)", rec["links"]["self_html"] if "self_html" in rec["links"] else url,
                              rec["metadata"].get("license", {}).get("id", "CC BY 4.0"),
                              "HISTORICAL hourly-derived CONSUMPTION- and PRODUCTION-based average rates (kg/MWh), for-electricity, adjusted",
                              version=rec["metadata"].get("version"), data_year=year, doi=rec.get("doi")),
                 "annual": annual, "monthly_mean_of_hourly": monthly})


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


SOURCES = {"neso": neso, "eia930": eia930, "egrid_states": egrid, "ember": ember, "oge": oge}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=",".join(SOURCES))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    status = {}
    for name in a.only.split(","):
        if not a.force and fresh(name):
            status[name] = "skipped: fresh"
            continue
        try:
            SOURCES[name]()
            status[name] = "ok"
        except Exception as e:  # keep the old file; mark the failure
            status[name] = f"failed: {type(e).__name__}: {str(e)[:200]}"
            old = gd.load_cache(name)
            if old:
                old["meta"]["last_attempt"] = {"at": NOW.isoformat(timespec="seconds"), "status": status[name]}
                save(name, old)
        print(name, status[name])
    return status


if __name__ == "__main__":
    main()
