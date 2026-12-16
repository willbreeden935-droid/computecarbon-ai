"""Build the local infrastructure evidence database (SQLite).

Mirrors db/migrations/001_infrastructure.sql (Supabase/PostGIS) with SQLite
types so it runs with no server and no credentials.  Rebuilt from the
versioned JSON in computecarbon/data/infra/, so it is a cache, not a source.

  python -m computecarbon.infra_db  [path]   (default: computecarbon_infra.db)
"""
from __future__ import annotations

import json
import sqlite3
import sys

from . import attribution, infra

SCHEMA = """
create table source_documents (id text primary key, publisher text, url text, file_url text,
  methodology_url text, passage text, retrieved text);
create table serving_providers (id text primary key, name text, kind text);
create table cloud_regions (provider_id text, region_code text, name text, geography text,
  country_iso3 text, grid_zone text, primary key (provider_id, region_code));
create table efficiency_observations (id text primary key, superseded_by text, provider_id text, metric text check (metric in ('pue','wue')),
  scope text, entity_name text, region_code text, country text, period text, value real, original_text text,
  status text check (status in ('reported','not_reported','not_applicable')), unit text, water_type text,
  definition text, source_id text, extraction text, extraction_confidence text, evidence_quality text,
  review_status text, retrieved text,
  check (status <> 'reported' or value is not null), check (status = 'reported' or value is null));
create table deployment_configs (id text primary key, label text, provider_id text, evidence_level text,
  candidate_regions text, doc_url text, notes text, verifiable integer);
create table grid_factors (zone text primary key, kg_per_kwh real, source text, method text, gen_water_l_per_kwh real);
create trigger obs_no_delete before delete on efficiency_observations begin select raise(abort, 'append-only'); end;
create trigger obs_no_update before update of value, status, period on efficiency_observations
  begin select raise(abort, 'append-only: insert a new row and set superseded_by'); end;
"""

PROVIDERS = [("aws", "Amazon Web Services", "cloud"), ("google", "Google", "cloud"), ("microsoft", "Microsoft", "cloud"),
             ("anthropic", "Anthropic", "model_api"), ("openai", "OpenAI", "model_api"), ("mistral", "Mistral AI", "model_api")]


def build(path: str = "computecarbon_infra.db") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    for t in ("source_documents", "serving_providers", "cloud_regions", "efficiency_observations",
              "deployment_configs", "grid_factors"):
        con.execute(f"drop table if exists {t}")
    con.executescript(SCHEMA)
    obs = infra.observations()
    for s in obs["sources"].values():
        con.execute("insert into source_documents values (?,?,?,?,?,?,?)",
                    (s["id"], s["publisher"], s["url"], s.get("file_url"), s.get("methodology_url"), s.get("passage"), "2026-12-16"))
    con.executemany("insert into serving_providers values (?,?,?)", PROVIDERS)
    for code, (name, geo, zone, iso) in infra.AWS_REGIONS.items():
        con.execute("insert into cloud_regions values (?,?,?,?,?,?)", ("aws", code, name, geo, iso, zone))
    for o in obs["observations"]:
        con.execute("insert into efficiency_observations values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (o["id"], None, o["provider"], o["metric"], o["scope"], o["name"], o["region_code"], o["country"], o["period"],
                     o["value"], o["original"], o["status"], o["unit"], o["water_type"], o["definition"], o["source_id"],
                     o["extraction"], o["extraction_confidence"], o["evidence_quality"], o["review_status"], o["retrieved"]))
    for k, d in attribution.DEPLOYMENTS.items():
        con.execute("insert into deployment_configs values (?,?,?,?,?,?,?,?)",
                    (k, d["label"], d["provider"], d["level"], json.dumps(d["candidates"]), d["doc"], d["note"], int(d["verifiable"])))
    zones = sorted({v[2] for v in infra.AWS_REGIONS.values()} | {"WOR", "USA", "FRA", "SWE", "NLD"})
    for z in zones:
        g = infra.grid_factor(z)
        con.execute("insert into grid_factors values (?,?,?,?,?)", (z, g["kg_per_kwh"], g["source"], g.get("method"), g.get("gen_water_l_per_kwh")))
    con.commit()
    return con


if __name__ == "__main__":
    c = build(sys.argv[1] if len(sys.argv) > 1 else "computecarbon_infra.db")
    print({t: c.execute(f"select count(*) from {t}").fetchone()[0] for t in
           ("source_documents", "cloud_regions", "efficiency_observations", "deployment_configs", "grid_factors")})
