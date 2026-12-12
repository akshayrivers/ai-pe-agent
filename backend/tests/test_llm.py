import json

from app.llm import LLMClient


def test_repairs_malformed_tool_json():
    calls = {"n": 0}

    def primary(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            return "not json", 3, 2
        return '{"thought":"ok","tool":"ask_user","arguments":{"question":"hi"}}', 4, 5

    client = LLMClient(primary=primary, sleeper=lambda _seconds: None)
    result = client.complete(purpose="tool_step", messages=[{"role": "user", "content": "x"}], observation={})
    assert calls["n"] == 2
    assert json.loads(result.text)["tool"] == "ask_user"


def test_parse_json_finds_object_in_preamble():
    from app.llm import parse_json

    data = parse_json('Here is the object:\n{"tool":"read_config","arguments":{}}\nThanks')
    assert data["tool"] == "read_config"


def test_rate_limit_uses_longer_backoff():
    waits = []

    def primary(_messages):
        class Limited(Exception):
            status_code = 429

        raise Limited()

    client = LLMClient(primary=primary, sleeper=lambda seconds: waits.append(seconds))
    try:
        client.complete(purpose="classify", messages=[], observation={})
    except Exception:
        pass
    assert waits
    assert min(waits) >= 2


def test_falls_back_when_primary_is_down():
    def primary(_messages):
        raise RuntimeError("down")

    def fallback(_messages):
        return '{"type":"bug"}', 1, 1

    client = LLMClient(primary=primary, fallback=fallback, sleeper=lambda _seconds: None)
    result = client.complete(purpose="classify", messages=[], observation={})
    assert result.provider == "fallback"
    assert "bug" in result.text


def test_quota_error_switches_and_cools_down(monkeypatch):
    import app.llm as llm
    from app.config import reset_settings
    from app.llm import reset_llm

    calls = []

    def fake(base, key, model, messages, max_tokens=700):
        calls.append(base)
        if "primary" in base:
            err = Exception("Rate limit reached. tokens per day. try again in 15m")
            err.status_code = 429
            raise err
        return '{"type": "bug", "confidence": 0.9}', 4, 2

    monkeypatch.setattr(llm, "_openai_complete", fake)
    monkeypatch.setenv("LLM_MODE", "live")
    monkeypatch.setenv("LLM_BASE_URL", "https://primary.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "primary-key")
    monkeypatch.setenv("LLM_FALLBACK_BASE_URL", "https://fallback.example/v1")
    monkeypatch.setenv("LLM_FALLBACK_API_KEY", "fallback-key")
    monkeypatch.setenv("LLM_FALLBACK_MODEL", "gemini-3.5-flash-lite")
    llm._primary_down_until = 0.0
    reset_settings()
    reset_llm()
    try:
        client = LLMClient(sleeper=lambda _seconds: None)
        first = client.complete(purpose="classify", messages=[{"role": "user", "content": "{}"}], observation={})
        assert first.provider == "fallback"
        assert "tokens per day" in first.fallback_reason
        assert calls[0].startswith("https://primary")
        calls.clear()
        second = client.complete(purpose="classify", messages=[{"role": "user", "content": "{}"}], observation={})
        assert second.provider == "fallback"
        assert calls[0].startswith("https://fallback")
        assert llm._cooldown_seconds(Exception("try again in 15m10.5s")) >= 900
    finally:
        llm._primary_down_until = 0.0
        reset_settings()
        reset_llm()
