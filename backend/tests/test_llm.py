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


def test_falls_back_when_primary_is_down():
    def primary(_messages):
        raise RuntimeError("down")

    def fallback(_messages):
        return '{"type":"bug"}', 1, 1

    client = LLMClient(primary=primary, fallback=fallback, sleeper=lambda _seconds: None)
    result = client.complete(purpose="classify", messages=[], observation={})
    assert result.provider == "fallback"
    assert "bug" in result.text
