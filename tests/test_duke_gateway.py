"""Duke AI Gateway connector. All HTTP is answered by a mock transport (labeled fixtures); Duke is never contacted."""
import json

import httpx
import pytest

from computecarbon import duke_gateway as dg
from computecarbon import model_match

KEY = "sk-test-not-a-real-key"


def transport(calls):
    def handler(req: httpx.Request):
        calls.append(req)
        assert req.headers["authorization"] == f"Bearer {KEY}"
        p = req.url.path
        if p == "/v1/models":
            return httpx.Response(200, json={"object": "list", "data": [
                {"id": "gpt-4o", "owned_by": "openai"}, {"id": "Llama-3.3-70B-Instruct", "owned_by": "openai"},
                {"id": "mystery-model", "owned_by": "openai"}]})
        if p == "/model/info":
            return httpx.Response(403, json={"error": "admin only"})
        if p == "/key/info":
            return httpx.Response(200, json={"key": "x", "info": {"spend": 0.12, "max_budget": 1.0, "budget_duration": "1d"}})
        if p == "/v1/chat/completions":
            body = json.loads(req.content)
            return httpx.Response(200, headers={"x-litellm-response-cost": "0.00123", "x-litellm-model-api-base": "https://example.openai.azure.com",
                                                "x-litellm-key-spend": "0.12"},
                                  json={"model": body["model"], "choices": [{"message": {"content": "FIXTURE ANSWER"}}],
                                        "usage": {"prompt_tokens": 900, "completion_tokens": 150, "completion_tokens_details": {"reasoning_tokens": 0}}})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def gw(calls, **kw):
    return dg.DukeGateway(api_key=KEY, transport=transport(calls), **kw)


def test_no_key_is_explained(monkeypatch):
    monkeypatch.delenv(dg.KEY_ENV, raising=False)
    with pytest.raises(dg.NoKey, match="dashboard.ai.duke.edu"):
        dg.DukeGateway().list_models()


def test_key_never_in_repr():
    assert KEY not in repr(dg.DukeGateway(api_key=KEY))


def test_list_models_labels_methods():
    calls = []
    m = {x["id"]: x for x in gw(calls).list_models()}
    assert calls[0].url == "https://litellm.oit.duke.edu/v1/models"
    assert m["gpt-4o"]["energy_method"] == "ecologits"
    assert m["Llama-3.3-70B-Instruct"]["energy_method"] == "size" and m["Llama-3.3-70B-Instruct"]["params_b"] == 70
    assert m["mystery-model"]["energy_method"] == "unknown"
    assert all(x["hosting_hint"]["verified"] is False for x in m.values())


def test_optional_endpoints_degrade():
    calls = []
    g = gw(calls)
    assert g.model_info()["status"].startswith("not permitted")
    assert g.key_info()["max_budget_usd"] == 1.0
    assert str(calls[0].url) == "https://litellm.oit.duke.edu/model/info"


def test_chat_refuses_without_permission(monkeypatch):
    monkeypatch.delenv(dg.ALLOW_ENV, raising=False)
    calls = []
    with pytest.raises(dg.ChargesNotAllowed):
        gw(calls).chat("gpt-4o", [{"role": "user", "content": "hi"}])
    assert calls == []  # nothing was sent


def test_chat_receipt_has_no_text_and_uses_reported_usage():
    calls = []
    out = gw(calls, allow_charges=True).chat("gpt-4o", [{"role": "user", "content": "SECRET PROMPT"}])
    r = out["receipt"]
    assert out["answer"] == "FIXTURE ANSWER"
    assert "SECRET" not in json.dumps(r) and "FIXTURE ANSWER" not in json.dumps(r)
    assert r["tokens"] == {"input": 900, "output": 150, "reasoning": 0, "cached_input": None, "label": "provider-reported"}
    assert r["gateway_cost_usd"] == pytest.approx(0.00123)
    assert "x-litellm-key-spend" not in r["gateway_headers"]
    assert r["hosting_hint"]["hosting"] == "cloud: Microsoft Azure" and r["hosting_hint"]["verified"] is False
    assert r["location_level"] == 5
    e = r["energy_wh"]
    assert 0 < e["low"] <= e["central"] <= e["high"]


def test_self_hosted_water_unavailable_not_zero():
    est = dg.estimate("Llama-3.3-70B-Instruct", 800, 400)
    assert est["water_ml"] is None and est["labels"]["water"] == "unavailable"
    assert "North Carolina" in est["grid_note"]
    assert dg.estimate("mystery-model", 800, 400)["energy_wh"] is None


def test_compare_needs_no_request():
    rows = dg.DukeGateway(api_key=None).compare(["gpt-4o", "gpt-4o-mini", "mystery-model"])
    assert rows[-1]["model"] == "mystery-model"
    assert rows[0]["energy_wh"]["central"] <= rows[1]["energy_wh"]["central"]


def test_model_match_versions_not_lookalikes():
    assert model_match.resolve("gpt-4.1-nano")["label"] != "gpt-4.1"
    assert model_match.resolve("gpt-4o-2024-08-06")["kind"] == "ecologits"


def test_api_endpoints(monkeypatch):
    from fastapi.testclient import TestClient
    from computecarbon.api import app
    monkeypatch.delenv(dg.KEY_ENV, raising=False)
    c = TestClient(app)
    assert c.get("/api/v1/duke/gateway/models").status_code == 503
    r = c.post("/api/v1/duke/gateway/compare", json={"models": ["gpt-4o-mini", "Llama-3.1-8B-Instruct"]})
    assert r.status_code == 200 and len(r.json()["rows"]) == 2
    r = c.post("/api/v1/duke/receipt", json={"model": "gpt-4o", "usage": {"prompt_tokens": 20, "completion_tokens": 132}})
    assert r.json()["tokens"]["output"] == 132
