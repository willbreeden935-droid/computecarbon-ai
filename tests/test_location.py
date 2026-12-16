"""Tests for the location-aware engine: units, boundaries, evidence, interpreter, API."""
import json

import pytest

from computecarbon import attribution, bedrock, calc, engine, infra
from computecarbon.calc import BoundaryError, Triple
from computecarbon.task_interpreter import interpret


# ---- units
def test_unit_conversions():
    assert calc.convert(1, "kWh", "Wh") == pytest.approx(1000)
    assert calc.convert(2500, "g", "kg") == pytest.approx(2.5)
    assert calc.convert(750, "mL", "L") == pytest.approx(0.75)


def test_triple_multiplication_bounds():
    t = Triple.of(1, 3) * Triple.of(2, 4)
    assert (t.low, t.central, t.high) == (2, 6, 12)


# ---- PUE once
def test_facility_energy_applies_pue_once():
    f = calc.facility_energy(Triple.of(0.002), Triple.of(1.15))
    assert f.central == pytest.approx(0.0023)


def test_pue_twice_refused():
    with pytest.raises(BoundaryError):
        calc.facility_energy(Triple.of(0.002), Triple.of(1.15), it_boundary="facility")


def test_pue_below_one_refused():
    with pytest.raises(ValueError):
        calc.facility_energy(Triple.of(0.002), Triple.of(0.9))


def test_engine_uses_it_energy_before_pue():
    s = interpret("Write an email", output_tokens=300)
    it, _, d = engine.it_energy_per_request("claude-haiku-5-5", 300, 300, 300)
    assert d["low"]["facility_kwh"] == pytest.approx(d["low"]["it_kwh"])  # PUE=1 inside the EcoLogits port
    r = engine.estimate(s, "claude-haiku-5-5", "bedrock-in-region", region="eu-west-1")
    pue = r["location"]["pue"]["central"]
    assert r["footprint"]["facility_energy"]["central"] == pytest.approx(r["footprint"]["it_energy"]["central"] * pue)


# ---- carbon
def test_co2e_formula_and_units():
    g = calc.operational_co2e_g(Triple.of(0.01), Triple.of(0.4))
    assert g.central == pytest.approx(4.0)  # 0.01 kWh x 0.4 kg/kWh = 4 g


def test_market_based_needs_source_and_never_defaults_to_zero():
    out = calc.footprint(Triple.of(0.001), Triple.of(1.1), Triple.of(0.3))
    assert out["co2e_market_based"]["status"] == "not_computed"
    with pytest.raises(ValueError):
        calc.footprint(Triple.of(0.001), Triple.of(1.1), Triple.of(0.3), market_factor_kg_per_kwh=0.0)


# ---- water
def test_wue_uses_it_energy_denominator():
    w = calc.onsite_water_l(Triple.of(1.0), {"status": "reported", "value": 0.12, "unit": "L/kWh_IT"})
    assert w["value"]["central"] == pytest.approx(0.12)


def test_wrong_wue_denominator_refused():
    with pytest.raises(BoundaryError):
        calc.onsite_water_l(Triple.of(1.0), {"status": "reported", "value": 0.12, "unit": "L/kWh_facility"})


@pytest.mark.parametrize("status", ["not_applicable", "unknown", "unavailable", "not_reported"])
def test_missing_water_is_never_zero(status):
    w = calc.onsite_water_l(Triple.of(1.0), {"status": status, "value": None})
    assert w["value"] is None and w["status"] in ("not_applicable", "unknown")


def test_onsite_and_generation_water_kept_separate():
    out = calc.footprint(Triple.of(0.001), Triple.of(1.1), Triple.of(0.3),
                         wue={"status": "reported", "value": 0.1, "unit": "L/kWh_IT"}, gen_water_l_per_kwh=3.0)
    assert out["onsite_water"]["value"]["central"] == pytest.approx(0.0001)
    assert out["generation_water"]["value"]["central"] == pytest.approx(0.0033)


def test_embodied_not_added_to_operational():
    out = calc.footprint(Triple.of(0.001), Triple.of(1.0), Triple.of(0.5), embodied_g=Triple.of(10))
    assert out["co2e_location_based"]["central"] == pytest.approx(0.5)
    assert out["embodied_co2e"]["central"] == 10


# ---- PUE/WUE evidence
def test_aws_regional_values_match_published_table():
    e = infra.efficiency("aws", "us-east-1")
    assert e["pue"]["value"] == 1.15 and e["pue"]["period"] == "CY2025"
    assert e["wue"]["value"] == 0.06 and e["wue"]["water_type"] == "withdrawal"
    assert infra.efficiency("aws", "ap-southeast-3")["wue"]["value"] == 2.85


def test_aws_na_water_stays_not_applicable():
    e = infra.efficiency("aws", "ap-south-1")
    assert e["wue"]["status"] == "not_applicable" and e["wue"]["value"] is None


def test_region_without_own_value_falls_back_to_geography_and_says_so():
    e = infra.efficiency("aws", "eu-north-1")
    assert e["pue"]["value"] == 1.11 and e["pue"]["fallback"] and "Europe" in e["pue"]["note"]


def test_no_observation_is_zero_without_status():
    obs = infra.observations()["observations"]
    for o in obs:
        if o["status"] != "reported":
            assert o["value"] is None
        else:
            assert o["value"] is not None
            if o["metric"] == "pue":
                assert o["value"] >= 1


def test_region_to_grid_mapping():
    assert infra.grid_factor("US-VA")["kg_per_kwh"] == pytest.approx(0.2448)
    assert infra.grid_factor("SWE")["kg_per_kwh"] < infra.grid_factor("IND")["kg_per_kwh"]


# ---- evidence levels
def test_bedrock_profile_is_pending_until_cloudtrail():
    a = attribution.attribute("bedrock-us-profile")
    assert a["level"] == "L3" and a["verification_pending"]
    assert "pending verification" in a["status_text"]
    v = attribution.attribute("bedrock-us-profile", cloudtrail_region="us-west-2")
    assert v["level"] == "L1" and v["regions"][0]["region_code"] == "us-west-2"


def test_cloudtrail_only_for_aws():
    with pytest.raises(ValueError):
        attribution.attribute("anthropic-us", cloudtrail_region="us-east-1")


def test_unknown_location_is_l4_with_range():
    a = attribution.attribute("default-global")
    assert a["level"] == "L4" and a["grid"].low < a["grid"].central < a["grid"].high
    assert "IP address" in a["never_inferred_from"]


def test_no_facility_claims():
    for k in attribution.DEPLOYMENTS:
        a = attribution.attribute(k, region="us-east-1" if k == "bedrock-in-region" else None,
                                  zone="US-VA" if k in ("vertex-regional", "azure-regional", "self-hosted") else None)
        assert all("facility" not in r for r in a["regions"])


# ---- CloudTrail parsing (fixture shaped like a LookupEvents item)
EVENT = {"CloudTrailEvent": json.dumps({
    "eventSource": "bedrock.amazonaws.com", "eventName": "Converse", "awsRegion": "us-east-1",
    "eventTime": "2026-12-16T10:00:00Z", "requestID": "req-123",
    "requestParameters": {"modelId": "us.anthropic.example"},
    "additionalEventData": {"inferenceRegion": "us-west-2"}})}


class FakePaginator:
    def paginate(self, **kw):
        return [{"Events": [EVENT]}]


class FakeCT:
    def get_paginator(self, name):
        return FakePaginator()


def test_parse_cloudtrail_event():
    p = bedrock.parse_event(EVENT)
    assert p["inference_region"] == "us-west-2" and p["request_id"] == "req-123"


def test_verify_sets_l1_from_cloudtrail():
    rec = {"request_id": "req-123", "source_region": "us-east-1", "is_profile": True,
           "started_at": "2026-12-16T10:00:00+00:00", "status": bedrock.PENDING}
    v = bedrock.verify(rec, client=FakeCT())
    assert v["status"] == "verified" and v["inference_region"] == "us-west-2" and v["evidence_level"] == "L1"


def test_verify_stays_pending_when_not_found():
    rec = {"request_id": "other", "source_region": "us-east-1", "is_profile": True,
           "started_at": "2026-12-16T10:00:00+00:00", "status": bedrock.PENDING}
    assert bedrock.verify(rec, client=FakeCT())["status"] == bedrock.PENDING


def test_bedrock_run_requires_charge_authorization():
    with pytest.raises(PermissionError):
        bedrock.run("x", "hi", "us-east-1")


# ---- interpreter
def test_interpreter_counts_and_categories():
    s = interpret("Draft replies to 50 customer emails")
    assert s.category == "email" and s.requests == 50
    s = interpret("Summarize a 40-page sustainability report")
    assert s.category == "summarize" and s.document_pages == 40 and s.input_tokens.central == 20000
    assert interpret("Analyze 300 rows of sales data").requests == 1


def test_interpreter_never_keeps_prompt_text():
    s = interpret("Summarize", prompt_text="CONFIDENTIAL merger memo text")
    assert "CONFIDENTIAL" not in s.model_dump_json()


def test_receipt_csv_has_all_fields():
    s = interpret("Write an email")
    r = engine.receipt(engine.estimate(s, "claude-haiku-5-5", "bedrock-in-region", region="us-east-1"))
    csv = engine.receipt_csv([r])
    assert csv.splitlines()[0].split(",") == engine.RECEIPT_FIELDS


# ---- API
def test_api_v1_endpoints():
    from fastapi.testclient import TestClient
    from computecarbon.api import app
    c = TestClient(app)
    assert c.post("/api/v1/tasks/analyze", json={"task": "Write an email"}).status_code == 200
    r = c.post("/api/v1/impact/estimate", json={"task": {"task": "Write an email"}, "model_id": "claude-haiku-5-5",
                                                 "deployment": "bedrock-us-profile"})
    assert r.status_code == 200 and r.json()["location"]["level"] == "L3"
    assert c.post("/api/v1/inference/run", json={"model": "x", "prompt": "hi"}).status_code == 403
    for u in ("/api/v1/models", "/api/v1/infrastructure/regions", "/api/v1/infrastructure/efficiency",
              "/api/v1/carbon-intensity?zone=DEU", "/api/v1/sources", "/api/v1/data/freshness"):
        assert c.get(u).status_code == 200, u
