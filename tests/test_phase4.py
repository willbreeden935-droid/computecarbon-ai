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
