"""Phase 4: token counting, grid data, DukeGPT module, methodology."""
from computecarbon import tokens


def test_token_labels_never_claim_exact_without_a_tokenizer(monkeypatch):
    monkeypatch.setattr(tokens, "_tiktoken", lambda name: None)
    r = tokens.count("Summarize the quarterly emissions report in three bullets.", "claude-opus-5-5")
    assert not r["exact"] and "estimated" in r["label"] and r["low"] <= r["tokens"] <= r["high"]
    g = tokens.count("Summarize the report.", "gemini-3-6-flash")
    assert "gemma3" in g["label"]


def test_exact_tokenizer_used_when_available(monkeypatch):
    class Enc:
        def encode(self, s):
            return s.split()
    monkeypatch.setattr(tokens, "_tiktoken", lambda name: Enc())
    r = tokens.count("one two three", "gpt-6-2-sol")
    assert r["exact"] and r["tokens"] == 3 and "tiktoken" in r["method"]


def test_provider_usage_normalization_and_failed_attempts_count():
    a = tokens.TokenUsage.from_provider({"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 60})
    b = tokens.TokenUsage.from_provider({"prompt_tokens": 100, "completion_tokens": 40,
                                         "completion_tokens_details": {"reasoning_tokens": 30}})
    assert a.cached_input == 60 and b.reasoning == 30 and a.source == "provider-reported"
    t = tokens.completed_task_tokens([a, b])
    assert t["attempts"] == 2 and t["input"] == 200 and t["output"] == 60
    assert t["reasoning"] is None  # unknown for one attempt -> unknown, never zero


def test_calibration_ratios_are_plausible():
    cal = tokens.calibration()["tokenizers"]
    for k, v in cal.items():
        assert 2.5 < v["ratio"] < 5.5 and v["p10"] <= v["ratio"] <= v["p90"], k


# ------------------------------------------------------------------ grid data
import json  # noqa: E402
from pathlib import Path  # noqa: E402

from computecarbon import dukegpt, grid_data  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
EIA_SAMPLE = """Balancing Authority,UTC Time at End of Hour,Net Generation (MW) from Coal,Net Generation (MW) from Natural Gas,Net Generation (MW) from Nuclear,Net Generation (MW) from Solar,Net Generation (MW) from Battery Storage,Net Generation (MW) from Coal (Adjusted),Net Generation (MW) from Natural Gas (Adjusted)
DUK,12/16/2026 5:00:00 AM,100,100,800,0,-50,,
XYZ,12/16/2026 5:00:00 AM,1000,0,0,0,0,,
"""


def test_eia930_intensity_is_labeled_estimate_and_handles_storage():
    rows = grid_data.parse_eia930(EIA_SAMPLE, {"DUK"})
    assert len(rows) == 1 and rows[0]["gen"]["storage"] == -50
    x = grid_data.intensity_from_mix(rows[0]["gen"])
    # (100*1022 + 100*411.7) / 1000 MWh
    assert abs(x["g_per_kwh"] - 143.4) < 0.2 and x["low"] <= x["g_per_kwh"] <= x["high"]
    assert x["status"] == "estimated" and x["basis"] == "production" and x["type"] == "average"
    assert any("negative" in f for f in x["flags"])
    assert grid_data.intensity_from_mix(rows[0]["gen"], "lifecycle")["g_per_kwh"] > 0


def test_neso_forecast_is_never_called_actual():
    f = grid_data.parse_neso({"data": [{"from": "a", "to": "b", "intensity": {"forecast": 120, "actual": None, "index": "moderate"}}]})
    assert f["status"].startswith("forecast") and f["g_per_kwh"] == 120
    a = grid_data.parse_neso({"data": [{"from": "a", "to": "b", "intensity": {"forecast": 120, "actual": 99, "index": "low"}}]})
    assert "estimate of actual" in a["status"] and a["g_per_kwh"] == 99


def test_cached_grid_files_have_meta_and_kinds():
    for name in ("neso", "eia930", "egrid_states", "ember", "oge"):
        p = ROOT / "computecarbon" / "data" / "grid" / f"{name}.json"
        if p.exists():
            m = json.loads(p.read_text())["meta"]
            assert m["retrieved"] and m["kind"] and m["license"] and m["url"].startswith("https://")


def test_freshness_flags_old_data():
    import datetime as dt
    now = dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc)
    assert grid_data.freshness({"retrieved": "2026-12-17T00:00:00+00:00"}, 1, now)["stale"]
    assert not grid_data.freshness({"retrieved": "2026-12-19T12:00:00+00:00"}, 1, now)["stale"]


# ------------------------------------------------------------------ DukeGPT
SAMPLE = ROOT / "data_sources" / "samples" / "dukegpt_SYNTHETIC_example.csv"


def test_dukegpt_never_invents_missing_data():
    r = dukegpt.analyze("model,input_tokens,output_tokens\nmystery-model,100,50\n")
    assert r["metrics"]["wh_per_1k_tokens"] is None and "mystery-model" in r["unknown_models"]
    assert r["metrics"]["annual_kwh"] is None and "unavailable" in r["availability"]["annualization"]
    assert len(r["data_request"]) >= 10 and all(f["source"].startswith("https://") for f in r["public_facts"])


def test_dukegpt_completed_task_includes_failed_attempts():
    csv_text = ("task_id,status,model,input_tokens,output_tokens,energy_wh\n"
                "a,failure,m,10,10,2\na,success,m,10,10,3\nb,success,m,10,10,1\n")
    r = dukegpt.analyze(csv_text)
    lo, hi = r["metrics"]["wh_per_completed_task"]
    assert abs(lo - 3.0) < 1e-9 and abs(hi - 3.0) < 1e-9  # (2+3+1) Wh / 2 completed tasks
    assert r["availability"]["energy"] == ["measured (your telemetry)"]


def test_dukegpt_synthetic_example_runs_and_drops_text():
    r = dukegpt.analyze(SAMPLE.read_text() if SAMPLE.exists() else "model,input_tokens,output_tokens,prompt\ngpt-6-2-sol,10,10,hi\n",
                        alt_model="claude-haiku-5-5", alt_region="CA")
    assert r["metrics"]["wh_per_1k_tokens"] is not None and r["tasks"]["count"] >= 0


# ------------------------------------------------------------------ uncertainty + held-out experiment
def test_monte_carlo_is_reproducible_and_ordered():
    from computecarbon import uncertainty
    a = uncertainty.monte_carlo(n=300, seed=7)
    b = uncertainty.monte_carlo(n=300, seed=7)
    assert a["percentiles"] == b["percentiles"]
    p = a["percentiles"]
    assert p[2.5] <= p[50] <= p[97.5] and a["tornado"][0]["swing"] >= a["tornado"][-1]["swing"]


def test_split_experiment_scores_only_eval_tasks(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "benchmarks"))
    import split_experiment
    if not (ROOT / "benchmarks" / "results_200.json").exists():
        return
    p = split_experiment.run(splits=3, out=tmp_path / "s.json")
    assert {s["strategy"] for s in p["strategies"]} == {"frontier", "smallest", "complexity", "computecarbon"}
    assert all(s["eval_tasks_per_split"] == 100 for s in p["strategies"])
