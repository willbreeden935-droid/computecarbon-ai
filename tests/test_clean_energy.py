"""Clean Energy AI: hourly pattern, equivalencies and simulator."""
from fastapi.testclient import TestClient

from computecarbon import clean_energy as ce
from computecarbon.api import app


def test_equivalencies_use_epa_factors():
    e = ce.equivalencies(393.0)  # 0.393 t = 1000 miles
    assert round(e["miles_driven"]["value"]) == 1000
    assert "epa.gov" in e["source"]["url"]


def test_hourly_pattern_is_labeled_and_complete():
    p = ce.hourly_pattern("DUK")
    assert len(p["hours"]) >= 20 and len(p["cleanest"]) == 3
    assert "not a forecast" in p["label"] and "timing you control" in p["applies_to"]
    assert min(h["g_per_kwh"] for h in p["hours"]) == next(h["g_per_kwh"] for h in p["hours"] if h["hour"] == p["cleanest"][0])
    assert ce.hourly_pattern("NOPE")["status"] == "unavailable"


def test_simulate_multiplies_and_keeps_missing_water():
    r = ce.simulate(wh_per_answer={"low": 0.1, "central": 0.2, "high": 0.4}, answers_per_day=10, people=2, days_per_year=100)
    assert r["answers"] == 2000 and abs(r["energy_kwh"]["central"] - 0.4) < 1e-9
    assert r["water_l"] is None and r["labels"]["water"] == "unavailable"
    assert "no weather event" in r["note"]


def test_api():
    c = TestClient(app)
    assert c.get("/api/v1/clean/hours", params={"ba": "DUK"}).json()["ba"] == "DUK"
    assert c.get("/api/v1/clean/hours", params={"ba": "XX"}).status_code == 404
    r = c.post("/api/v1/clean/simulate", json={"wh_per_answer": {"low": 1, "central": 2, "high": 3}, "answers_per_day": 1}).json()
    assert r["energy_kwh"]["central"] == 0.5
