"""Data center intelligence database: integrity rules (no invented zeros, levels from documentation, map points labeled)."""
from fastapi.testclient import TestClient

from computecarbon import infra
from computecarbon.api import app

D = infra.datacenters()


def test_sites_cover_published_sources():
    prov = {s["provider"] for s in D["sites"]}
    assert prov == {"google", "aws", "microsoft"}
    assert sum(s["provider"] == "google" for s in D["sites"]) >= 25
    assert sum(s["provider"] == "aws" for s in D["sites"]) >= 20


def test_no_invented_zeros_and_missing_values_explained():
    for s in D["sites"]:
        for p in s["pue"]:
            assert p is None or (p["value"] >= 1.0 if p["status"] == "reported" else p["value"] is None)
        if s["provider"] == "google":
            assert s["wue"] is None and "not zero" in s["wue_note"]
        if s.get("wue") and s["wue"]["status"] == "reported":
            assert s["wue"]["value"] is not None
        if s["provider"] == "aws" and not s["pue"]:
            assert s["pue_note"]


def test_map_points_are_labeled_places_not_buildings():
    for s in D["sites"]:
        if s["provider"] == "microsoft":
            assert s["map"] is None
            continue
        m = s["map"]
        assert -90 <= m["lat"] <= 90 and -180 <= m["lon"] <= 180 and m["basis"] and m["geonames_id"]
    assert any("not a building" in r or "never a building" in r for r in D["rules"])


def test_grid_factor_for_every_mapped_site():
    assert all(s["kg_per_kwh"] and 0 < s["kg_per_kwh"] < 1.2 for s in D["sites"] if s["map"])


def test_processing_levels_come_from_documentation():
    assert set(D["levels"]) == {"1", "2", "3", "4", "5"}
    for m in D["processing"]:
        assert 1 <= m["level"] <= 5
        assert m["level"] == 5 or m["url"].startswith("https://")
    consumer = [m for m in D["processing"] if "apps" in m["service"]]
    assert consumer and all(m["level"] == 5 for m in consumer)
    assert not any(m["level"] == 1 for m in D["processing"])  # no AI service publishes the building


def test_api():
    c = TestClient(app)
    r = c.get("/api/v1/infrastructure/datacenters", params={"provider": "google"}).json()
    assert r["sites"] and all(s["provider"] == "google" for s in r["sites"])
    assert len(c.get("/api/v1/infrastructure/processing").json()["modes"]) == len(D["processing"])


def test_competitor_matrix_is_sourced():
    import json
    from pathlib import Path
    d = json.loads((Path(__file__).parents[1] / "computecarbon/data/competitors.json").read_text())
    assert d["checked"] and len(d["rows"]) >= 6
    assert all(r["source"].startswith("https://") for r in d["rows"])
