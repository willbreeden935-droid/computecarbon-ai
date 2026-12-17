"""Open WebUI filter plugin: pure-function and hook tests (no Open WebUI needed)."""
import asyncio
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("ccf", Path(__file__).parents[1] / "integrations/openwebui/computecarbon_filter.py")
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


def test_matches_extension_engine_for_same_inputs():
    b = json.loads((Path(__file__).parents[1] / "extension/src/data/bundle.json").read_text())
    m = next(x for x in b["duke"]["models"] if x["match"] == "gpt-4o")
    r = F.estimate("azure/gpt-4o", 0, 100)
    assert abs(r["energy_wh"]["low"] - (m["energy_kwh"]["a_low"] + 100 * m["energy_kwh"]["b_low"]) * 1000) < 1e-9


def test_size_models_have_no_water_and_unknown_is_unavailable():
    r = F.estimate("Llama-3.3-70B-Instruct", 500, 200)
    assert r["water_ml"] is None and r["labels"]["water"] == "unavailable"
    assert F.estimate("mystery", 1, 1)["energy_wh"] is None
    assert F.method_for("gpt-4.1-nano")["kind"] == "unknown"


def test_outlet_status_and_append_without_storing():
    f = F.Filter()
    f.valves.mode = "both"
    events = []

    async def emit(e):
        events.append(e)
    body = {"model": "gpt-4o", "messages": [{"role": "user", "content": "SECRET"},
                                             {"role": "assistant", "content": "answer", "usage": {"prompt_tokens": 20, "completion_tokens": 132}}]}
    out = asyncio.run(f.outlet(body, {"valves": None}, emit))
    assert events[0]["type"] == "status" and "⚡" in events[0]["data"]["description"]
    assert "20+132 tokens (provider-reported)" in out["messages"][-1]["content"]
    assert "SECRET" not in events[0]["data"]["description"]


def test_outlet_falls_back_to_visible_text_and_respects_user_opt_out():
    f = F.Filter()
    body = {"model": "gpt-4o-mini", "messages": [{"role": "assistant", "content": "x" * 400}]}
    events = []

    async def emit(e):
        events.append(e)
    asyncio.run(f.outlet(body, None, emit))
    assert events
    class UV:
        show_receipt = False
    events.clear()
    asyncio.run(f.outlet(body, {"valves": UV()}, emit))
    assert not events


def test_admin_params_valve_and_inlet_passthrough():
    f = F.Filter()
    f.valves.model_params_b = "duke-chat=8"
    assert f._params("duke-chat") == 8
    b = {"messages": [{"role": "user", "content": "x"}]}
    assert f.inlet(b) is b
