"""Normalize provider-published PUE/WUE tables into evidence records.

Reads the raw tables in data_sources/raw/ and writes
computecarbon/data/infra/efficiency_observations.json.  Every record keeps the
original value text, unit, period, scope, metric definition, source URL and
how it was extracted.  Missing values stay missing:
  "—"   -> status "not_reported"   (value null)
  "N/A" -> status "not_applicable" (value null; AWS: no water used for cooling)

Usage:
  python scripts/import_efficiency.py                  # use the transcribed tables
  python scripts/import_efficiency.py --aws-csv f.csv  # use AWS's official CSV instead
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data_sources" / "raw"
OUT = ROOT / "computecarbon" / "data" / "infra" / "efficiency_observations.json"
RETRIEVED = "2026-12-16"

SRC = {
    "aws": {
        "id": "aws-sustainability-pue-wue",
        "publisher": "Amazon Web Services",
        "url": "https://sustainability.aboutamazon.com/products-services/aws-cloud",
        "file_url": "https://sustainability.aboutamazon.com/content/dam/sustainability-marketing-site/12-the-cloud/aws-pue-wue.csv",
        "methodology_url": "https://sustainability.aboutamazon.com/pue-methodology.pdf",
        "passage": "average PUE and WUE ratings for data center regions operated by AWS between January 1 and December 31 of each year. Data is not available (—) where AWS operated data centers less than 12 months or (N/A) where we did not use any water to cool data centers we operate.",
        "wue_definition": "liters of water withdrawn per kWh of IT load (withdrawal, onsite)",
        "pue_definition": "total facility energy / IT equipment energy, annual average (AWS methodology PDF)",
    },
    "google": {
        "id": "google-datacenters-efficiency",
        "publisher": "Google",
        "url": "https://datacenters.google/efficiency/",
        "passage": "Quarterly and trailing-twelve-month (TTM) PUE by campus, 2026 Q2.",
        "pue_definition": "Google comprehensive PUE (includes all overheads, measured continuously); TTM = trailing twelve months",
    },
    "microsoft": {
        "id": "microsoft-datacenters-efficiency",
        "publisher": "Microsoft",
        "url": "https://datacenters.microsoft.com/sustainability/efficiency/",
        "passage": "PUE and WUE for fully owned data centers operating at least 12 months, by fiscal year (FY24 = Jul 2023-Jun 2024, FY25 = Jul 2024-Jun 2025).",
        "wue_definition": "liters of water for humidification and cooling per kWh of IT load (onsite)",
        "pue_definition": "total facility energy / IT equipment energy, fiscal-year average",
    },
}


def parse(cell: str):
    c = (cell or "").strip()
    if c in ("—", "-", "–", ""):
        return None, "not_reported"
    if c.upper() == "N/A":
        return None, "not_applicable"
    return float(c), "reported"


def rec(provider, scope, name, metric, period, cell, *, region_code=None, country=None, extraction):
    s = SRC[provider]
    v, status = parse(cell)
    return {
        "provider": provider, "scope": scope, "name": name, "region_code": region_code, "country": country,
        "metric": metric, "value": v, "original": (cell or "").strip(), "status": status,
        "unit": "ratio" if metric == "pue" else "L/kWh_IT",
        "water_type": ("withdrawal" if provider == "aws" else "onsite_cooling_humidification") if metric == "wue" else None,
        "period": period, "definition": s.get(metric + "_definition"), "source_id": s["id"],
        "evidence_quality": "provider-reported", "extraction": extraction,
        "extraction_confidence": "high", "retrieved": RETRIEVED, "review_status": "auto-accepted",
    }


def aws(path: Path, extraction: str) -> list[dict]:
    out = []
    with path.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        name = r.get("name") or r.get("Geography") or r.get("AWS Region")
        level = r.get("level") or "region"
        scope = "geography" if level == "geography" else "cloud_region"
        for k, cell in r.items():
            m = re.fullmatch(r"(pue|wue)[ _](\d{4})", (k or "").strip().lower())
            if m:
                out.append(rec("aws", scope, name, m[1], f"CY{m[2]}", cell, region_code=r.get("aws_region_code") or None,
                               extraction=extraction))
    return out


def google() -> list[dict]:
    out = []
    with (RAW / "google_pue_2026q2_transcribed.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            scope = "fleet" if r["campus"] == "Fleet" else "campus"
            out.append(rec("google", scope, r["campus"], "pue", "2026Q2", r["quarterly_pue_2026q2"],
                           country=r["country"], extraction="transcribed from web page"))
            out.append(rec("google", scope, r["campus"], "pue", "TTM-2026Q2", r["ttm_pue_2026q2"],
                           country=r["country"], extraction="transcribed from web page"))
    return out


def microsoft() -> list[dict]:
    out = []
    with (RAW / "microsoft_pue_wue_fy24_fy25_transcribed.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for k in ("pue_fy24", "pue_fy25", "wue_fy24", "wue_fy25"):
                out.append(rec("microsoft", "geography", r["geography"], k[:3], k[4:].upper(), r[k],
                               extraction="transcribed from web page"))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--aws-csv", type=Path)
    a = ap.parse_args()
    if a.aws_csv:
        obs = aws(a.aws_csv, "official CSV")
    else:
        obs = aws(RAW / "aws_pue_wue_transcribed_2026-12-16.csv", "transcribed from web page")
    obs += google() + microsoft()
    for i, o in enumerate(obs):
        o["id"] = f"obs-{i:04d}"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"version": f"{RETRIEVED}.1", "sources": SRC, "observations": obs}, indent=1, ensure_ascii=False))
    print(f"wrote {len(obs)} observations to {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
