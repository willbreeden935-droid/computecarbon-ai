import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from computecarbon.estimator import estimate_call, linear_coefficients, catalog, grid_mixes
from computecarbon.router import recommend, Constraints, compare_strategies
from computecarbon.carbon import cloud_regions, region_options
from computecarbon.tracking import Tracker
from computecarbon.savings import annual_savings
from computecarbon import monitor
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "benchmarks"))
import run_benchmark as rb


def test_every_catalog_model_estimates():
    for m in catalog()["models"]:
        e = estimate_call(m["id"], 1000, 500)
        assert 0 < e.energy_kwh.low <= e.energy_kwh.high
        assert e.embodied_kgco2e.low >= 0
        assert e.energy_status in ("measured", "modeled")


def test_cost_matches_published_price():
    e = estimate_call("claude-sonnet-5-5", 1_000_000, 0 + 1)
    assert abs(e.cost_usd - (2.0 + 10.0 / 1e6)) < 1e-9
    assert estimate_call("claude-haiku-5-5", 200_000, 0 + 1).cost_usd > 200_000 * 0.5 / 1e6 - 1e-9


def test_emissions_equal_energy_times_grid_factor():
    e = estimate_call("claude-opus-5-5", 0, 1000)
    assert abs(e.usage_kgco2e.low - e.energy_kwh.low * grid_mixes()["USA"]["gwp"]) < 1e-12


def test_cleaner_grid_lowers_local_emissions():
    us = estimate_call("gemma-4-26b-a4b", 0, 1000, grid_zone="USA")
    fr = estimate_call("gemma-4-26b-a4b", 0, 1000, grid_zone="FRA")
    assert fr.usage_kgco2e.mid < us.usage_kgco2e.mid
    assert abs(fr.energy_kwh.mid - us.energy_kwh.mid) < 1e-12  # PUE not double counted


def test_linear_coefficients_reproduce_estimator():
    c = linear_coefficients("claude-sonnet-5-5")["energy_kwh"]
    e = estimate_call("claude-sonnet-5-5", 0, 777)
    assert abs(c["a_low"] + c["b_low"] * 777 - e.energy_kwh.low) < 1e-12
    assert abs(c["a_high"] + c["b_high"] * 777 - e.energy_kwh.high) < 1e-12


def test_router_respects_constraints():
    r = recommend("email", Constraints(local_only=True))
    assert r["recommended"] is None or "own computer" in r["recommended"]["label"]
    r = recommend("email", Constraints(approved_providers=["Anthropic"]))
    assert r["recommended"]["model_id"].startswith("claude") or "own computer" in r["recommended"]["label"]
    r = recommend("finance", Constraints(max_cost_usd=1e-9))
    assert r["recommended"] is None


def test_router_explains_and_saves_vs_largest():
    r = recommend("email")
    assert "Selected" in r["explanation"] and "would change if" in r["explanation"]
    assert r["savings_vs_largest"]["cost_usd"] >= 0


def test_quality_constrained_beats_cheapest_on_success():
    s = {x["strategy"]: x for x in compare_strategies({"email": 10, "coding": 10, "finance": 10})}
    assert s["quality_constrained"]["success_rate"] > s["always_cheapest"]["success_rate"]
    assert s["quality_constrained"]["cost_usd"] < s["always_largest"]["cost_usd"]


def test_regions_sorted_and_residency():
    opts = region_options(0.001, 1000, urgent=False, residency="US")
    assert all(o["country"] == "USA" for o in opts)
    assert opts == sorted(opts, key=lambda o: o["kg_co2e"])
    assert len(cloud_regions()) >= 30


def test_tracker_aggregates_task(tmp_path):
    t = Tracker(tmp_path / "t.db")
    with t.task("email") as h:
        h.call(model_id="gpt-6-luna", input_tokens=400, output_tokens=300)
        h.call(model_id="gpt-6-luna", input_tokens=400, output_tokens=300, is_retry=True)
        h.call(model_id=None, kind="retrieval")
        h.done(True, 1.0)
    s = t.task_summary(h.task_id)
    assert s["calls"] == 3 and s["retries"] == 1 and s["retrievals"] == 1 and s["succeeded"] == 1
    assert t.portfolio()["successful"] == 1
    # privacy: no prompt text stored
    assert t.db.execute("SELECT fingerprint FROM calls").fetchone()[0] is None
    assert t.purge_older_than(-1) == 1


def test_savings_calculator():
    r = annual_savings([{"task_type": "email", "per_month": 1000, "current_model": "gpt-6-2-astra"}])
    assert r["total"]["saved_cost"] > 0 and r["total"]["status"] == "modeled"


def test_monitor_runs_without_writing():
    ev = monitor.run_all(write=False)
    assert any(e["check"] == "scheduled_price" for e in ev)


def test_benchmark_harness_with_fake_backend():
    class Fake(rb.Backend):
        name = "fake"
        def chat(self, model, prompt, seed, temperature):
            answers = {"how many watt-hours": "17.5", "(17 * 23)": "379"}
            text = next((v for k, v in answers.items() if k in prompt), "no idea")
            return {"text": text, "input_tokens": 10, "output_tokens": 2, "reasoning_tokens": 0, "api_cost_usd": 0.0}
    tasks = [t for t in rb.load_tasks() if t["category"] == "math"]
    res = rb.run(Fake(), ["fake"], 1, tasks=tasks, progress=lambda *_: None)
    m = next(s for s in res["summary"] if s["category"] == "math")
    assert abs(m["success_rate"] - 2 / 3) < 1e-9
    # retry policy: the unparseable "no idea" reply is re-asked once
    row = next(r for r in res["rows"] if r["task"] == "math-1")
    assert row["retries"] == 1 and row["attempts"] == 2
    lo, hi = m["success_ci95"]
    assert 0 < lo < 2 / 3 < hi < 1
    assert res["pareto"] == ["fake"]


def test_graders_json_label_wordlimit():
    t = {"grader": "json", "answer": {"site": "Austin", "kwh": 1250000}}
    assert rb.grade(t, 'Here: {"site": "austin", "kwh": "1,250,000"}') == 1.0
    assert rb.grade(t, '{"site": "Austin", "kwh": 5}') == 0.5
    lab = {"grader": "label", "answer": "Scope 3", "choices": ["Scope 1", "Scope 2", "Scope 3"]}
    assert rb.grade(lab, "Scope 3") == 1.0
    assert rb.grade(lab, "Scope 1 or Scope 3") == 0.0  # hedging is not an answer
    w = {"grader": "contains_all", "answer": ["18%"], "max_words": 5}
    assert rb.grade(w, "cut 18%") == 1.0 and rb.grade(w, "a b c d e f 18%") == 0.0


def test_gateway_simulation_and_spend_limit():
    from computecarbon.gateway import Gateway, SpendLimitExceeded
    g = Gateway(spend_limit_usd=0.01)
    r = g.complete("anthropic/claude-haiku-5-5", [{"role": "user", "content": "hi"}], simulate=True, mock_text="ok")
    assert r.simulated and r.text == "ok" and r.cost_usd > 0 and r.price_source.startswith("catalog")
    assert r.kwh and r.energy_label.startswith("modeled")
    try:
        g.complete("anthropic/claude-opus-5-5", [{"role": "user", "content": "x" * 50000}], max_tokens=100000, simulate=True)
        raise AssertionError("spend limit not enforced")
    except SpendLimitExceeded:
        pass
    assert g.summary()["spent_usd"] == 0.0  # simulated calls cost nothing


def test_python_grader():
    t = {"grader": "python_tests", "answer": "assert f() == 1"}
    assert rb.grade(t, "```python\ndef f():\n    return 1\n```") == 1.0
    assert not rb.grade(t, "```python\ndef f():\n    return 2\n```")


def test_credit_meters():
    import datetime as dt
    from computecarbon.credits import Pool, TeamUsage, Policy, meter
    today = dt.date(2026, 12, 12)
    pools = [Pool("Anthropic", 1000, dt.date(2026, 12, 1), dt.date(2027, 1, 1))]
    usage = [TeamUsage("Finance", "finance", 2000, "claude-opus-5-5"), TeamUsage("Ops", "email", 5000, "claude-haiku-5-5")]
    r = meter(pools, usage, Policy(carbon_budget_kg=1, internal_carbon_price_usd_per_t=100), today)
    p = r["pools"][0]
    assert abs(p["used_usd"] - p["daily_burn_usd"] * 11) < 1e-9
    assert p["projected_runout"] is not None and p["runout_if_routed"] >= p["projected_runout"]
    assert r["carbon_budget"]["over"] in (True, False)
    fin = next(t for t in r["teams"] if t["team"] == "Finance")
    assert abs(fin["carbon_fee_usd"] - fin["kg"] / 1000 * 100) < 1e-12


def test_trace_matches_ecologits_and_labels_locations():
    from ecologits.estimations import text_impacts
    from computecarbon.trace import trace
    from computecarbon.estimator import model
    for mid in ("claude-opus-5-5", "gpt-6-luna", "ministral-8b"):
        r = text_impacts(model(mid)["ecologits_id"], 0, 800, datacenter_location="FRA")
        t = trace(mid, 800, "self", "FRA")["scenarios"][0]
        lo = getattr(r.energy.value, "min", r.energy.value)
        assert abs(lo - t["low"]["facility_kwh"]) < 1e-15
    b = trace("claude-sonnet-5-5", 500, "bedrock", "eu-north-1")
    assert b["scenarios"][0]["label"] == "verified" and b["scenarios"][0]["loc"]["id"] == "SWE"
    g = trace("claude-sonnet-5-5", 500, "anthropic-global")
    assert all(s["label"] == "assumed" for s in g["scenarios"]) and abs(sum(s["weight"] for s in g["scenarios"]) - 1) < 1e-9
    assert g["kg_range"][0] < g["kg_range"][1]


def test_external_registry_normalizers():
    from computecarbon.registry_sources import normalize_openrouter, normalize_hf, match_catalog
    from computecarbon.estimator import catalog
    orr = normalize_openrouter({"data": [{"id": "anthropic/claude-sonnet-5.5", "name": "Claude Sonnet 5.5", "context_length": 1000000,
                                          "pricing": {"prompt": "0.000002", "completion": "0.00001", "internal_reasoning": "-1"},
                                          "architecture": {"input_modalities": ["text", "image"]}}]}, retrieved="t")
    r = orr[0]
    assert r["price_in_per_m"] == 2.0 and r["price_out_per_m"] == 10.0 and r["reasoning_price_per_m"] is None
    assert "not direct provider" in r["label"]
    assert "claude-sonnet-5-5" in match_catalog(orr, catalog()["models"])
    hf = normalize_hf({"id": "Qwen/Qwen3-1.7B", "safetensors": {"total": 2031739904}, "cardData": {"license": "apache-2.0"}}, retrieved="t")
    assert hf["params"] == 2031739904 and hf["license"] == "apache-2.0" and "self-reported" in hf["label"]


def test_routing_experiment_runs_on_published_results():
    import importlib.util
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("rexp", root / "benchmarks" / "routing_experiment.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    res = m.run()
    assert set(res) == {"category_router", "best_single_model", "always_largest"}
    assert all(v["n"] == 90 for v in res.values())
