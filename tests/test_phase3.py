"""Phase 3: adaptive routing, run store, live grid signals, enterprise logs, /api/v1 routes."""
import random
from pathlib import Path

import pytest

from computecarbon import carbon_signals as cs
from computecarbon import enterprise, route_service
from computecarbon.adaptive import Beta, Learner, choose, complexity, format_ok
from computecarbon.runs import RunStore

SAMPLE = Path(__file__).resolve().parents[1] / "data_sources" / "samples" / "sample_usage_log.csv"


# ------------------------------------------------------------------ adaptive
def test_complexity_levels():
    assert complexity("What is 2+2?")[0] == "low"
    assert complexity("Write a Python function that computes payback in years", steps=2)[0] == "high"


def test_format_verifier_checks_format_not_truth():
    assert format_ok("42", {"grader": {"type": "number"}})[0]
    assert not format_ok("I cannot help with that.", {"grader": {"type": "number"}})[0]
    assert not format_ok("", None)[0]


def test_beta_interval_shrinks_with_data():
    a, b = Beta(2, 2).interval(), Beta(41, 41).interval()
    assert (b[1] - b[0]) < (a[1] - a[0])


def test_prior_is_centred_on_assumed_rate_and_data_overrides_it():
    lr = Learner(priors={"m": 0.9})
    assert abs(lr.posterior("m", "c", "low")[0].mean - 0.9) < 0.03
    for _ in range(20):
        lr.update("m", "c", "low", False)
    post, src = lr.posterior("m", "c", "low")
    assert post.mean < 0.2 and "prior" not in src


def test_choose_prefers_cheap_model_once_it_proves_itself():
    lr = Learner()
    models = [{"id": "small", "cost": 1.0}, {"id": "big", "cost": 10.0}]
    for i in range(30):
        lr.update("small", "c", "low", i % 10 != 0)  # 27/30
        lr.update("big", "c", "low", True)
    d = choose(lr, models, "c", "low", target=0.85)
    assert d["start"] == "small" and d["escalate_to"] == "big"
    assert choose(lr, models, "c", "low", rng=random.Random(1))["start"] in {"small", "big"}


# ------------------------------------------------------------------ run store + routing service
def test_runstore_never_stores_prompt_text(tmp_path):
    s = RunStore(str(tmp_path / "r.db"))
    row = s.add(prompt="SECRET quarterly numbers", model="m", category="c", complexity="low", graded_ok=1, simulated=0)
    dump = s.export_json()
    assert "SECRET" not in dump and row["task_hash"]
    assert s.outcomes() == [{"model": "m", "category": "c", "complexity": "low", "ok": True}]
    assert s.feedback(row["id"], False)["user_feedback"] == 0


def test_plan_makes_no_call_and_labels_prior(tmp_path):
    p = route_service.plan("Classify this support ticket as billing or technical", store=RunStore(str(tmp_path / "r.db")))
    assert p["decision"]["start"]
    assert "prior" in p["decision"]["p_start_source"]


def test_execute_requires_permission_for_real_calls(tmp_path, monkeypatch):
    monkeypatch.delenv("COMPUTECARBON_ALLOW_CHARGES", raising=False)
    with pytest.raises(PermissionError):
        route_service.execute("x", "y", store=RunStore(str(tmp_path / "r.db")))


def test_execute_simulated_records_metadata(tmp_path):
    s = RunStore(str(tmp_path / "r.db"))
    r = route_service.execute("Summarize this memo", "Revenue rose 5%.", store=s, simulate=True)
    assert r["simulated"] and r["spent_usd"] == 0 and r["attempts"]
    rows = s.all()
    assert rows and all(x["simulated"] == 1 for x in rows)
    assert s.outcomes() == []  # simulated runs never teach the router


# ------------------------------------------------------------------ grid signals
def test_signals_need_keys(monkeypatch):
    for k in ("ELECTRICITYMAPS_API_KEY", "WATTTIME_USERNAME", "WATTTIME_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(cs.SignalUnavailable):
        cs.electricity_maps_latest("US-CAL-CISO")
    with pytest.raises(cs.SignalUnavailable):
        cs.watttime_marginal("CAISO_NORTH")


def test_electricity_maps_is_average():
    seen = {}

    def fake(url, headers):
        seen.update(url=url, headers=headers)
        return {"zone": "US-CAL-CISO", "carbonIntensity": 210, "datetime": "2026-12-16T22:00:00Z", "isEstimated": True}
    d = cs.electricity_maps_latest("US-CAL-CISO", fetch=fake, key="k")
    assert d["kind"] == "average" and d["value"] == 210 and seen["headers"] == {"auth-token": "k"}


def test_watttime_moer_and_index_fallback():
    def full(url, headers):
        if url.endswith("/login"):
            return {"token": "t"}
        return {"data": [{"point_time": "x", "value": 1000}], "meta": {"units": "lbs_co2_per_mwh"}}
    d = cs.watttime_marginal("CAISO_NORTH", fetch=full, user="u", pw="p")
    assert d["kind"] == "marginal" and d["value"] == pytest.approx(453.6, abs=0.1)

    def index_only(url, headers):
        if url.endswith("/login"):
            return {"token": "t"}
        if "/forecast" in url:
            raise RuntimeError("403 plan does not include this region")
        return {"data": [{"point_time": "x", "value": 80}]}
    d = cs.watttime_marginal("PJM_DC", fetch=index_only, user="u", pw="p")
    assert d["kind"] == "marginal-index" and d["percentile"] == 80 and "value" not in d


def test_no_shift_advice_when_not_controllable():
    a = cs.advise(controllable=False, kind_of_work="api-request", marginal={"percentile": 95})
    assert a["shift"] is False
    assert cs.advise(controllable=True, kind_of_work="batch", marginal={"percentile": 95})["shift"] is True


# ------------------------------------------------------------------ enterprise
def test_enterprise_anonymizes_and_ranges():
    r = enterprise.analyze(SAMPLE.read_text(), months_in_log=1)
    assert "prompt" in r["dropped_content_columns"]
    flat = str(r)
    assert "@example.com" not in flat and "dropped" in flat
    assert {d["department"] for d in r["departments"]} == {"Finance", "Marketing", "Engineering", "Sustainability"}
    for o in r["opportunities"]:
        u = o["usd_saved"]
        assert u["low"] <= u["mid"] <= u["high"]
        assert "assumed" in o["p_success_source"] or "observed" in o["p_success_source"]


def test_enterprise_uses_observed_rates_when_enough():
    obs = {("claude-haiku-5-5", "email"): (2, 40)}  # haiku observed failing on email
    r = enterprise.analyze(SAMPLE.read_text(), observed=obs)
    assert not any(o["suggested_model"] == "claude-haiku-5-5" and o["task_type"] == "email" for o in r["opportunities"])


# ------------------------------------------------------------------ API
def test_api_routes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from computecarbon import api_v1
    from computecarbon.api import app
    monkeypatch.setattr(api_v1, "_STORE", RunStore(str(tmp_path / "r.db")))
    monkeypatch.delenv("COMPUTECARBON_ALLOW_CHARGES", raising=False)
    for k in ("ELECTRICITYMAPS_API_KEY", "WATTTIME_USERNAME", "WATTTIME_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    c = TestClient(app)
    assert c.post("/api/v1/route/plan", json={"task": "Draft a short email"}).status_code == 200
    assert c.post("/api/v1/route/run", json={"task": "t", "prompt": "p"}).status_code == 403
    r = c.post("/api/v1/route/run", json={"task": "Draft a short email", "prompt": "Thank the team", "simulate": True})
    assert r.status_code == 200
    rid = r.json()["attempts"][0]["run_id"]
    assert c.post("/api/v1/route/feedback", json={"run_id": rid, "ok": True}).status_code == 200
    assert c.post("/api/v1/route/feedback", json={"run_id": "nope", "ok": True}).status_code == 404
    assert len(c.get("/api/v1/runs").json()["runs"]) == 1
    assert c.get("/api/v1/grid/signal?zone=US-CAL-CISO").status_code == 503
    e = c.post("/api/v1/enterprise/analyze", json={"csv_text": SAMPLE.read_text(), "months_in_log": 1})
    assert e.status_code == 200 and e.json()["departments"]


# ------------------------------------------------------------------ continuous monitoring
def test_update_log_records_only_changes(tmp_path):
    import datetime as dt

    from computecarbon import monitor

    def fake(url):
        if "pypi.org" in url:
            return {"info": {"version": "99.0"}}
        return {"anthropic/claude-haiku-5-5": {"input_cost_per_token": 5e-6, "output_cost_per_token": 1e-5}}
    p = tmp_path / "log.json"
    first = monitor.update_public_log(p, fetch=fake, today=dt.date(2026, 12, 16))
    assert any(e["check"] == "price_crosscheck" and "Not applied" in e["impact"] for e in first)
    assert any(e["check"] == "package_versions" for e in first)
    assert monitor.update_public_log(p, fetch=fake, today=dt.date(2026, 12, 17)) == []
