from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

from app.config import get_settings


@dataclass
class LLMResult:
    text: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    model: str
    provider: str


def parse_json(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw)


class LLMClient:
    def __init__(self, primary=None, fallback=None, sleeper=None):
        self.primary = primary
        self.fallback = fallback
        self.sleeper = sleeper or time.sleep

    def complete(self, *, purpose: str, messages: list[dict], observation: dict) -> LLMResult:
        started = time.perf_counter()
        if self.primary is not None:
            text, tokens_in, tokens_out, provider = self._from_transport(messages)
            model = "transport"
        elif get_settings().llm_mode != "live":
            from app.agent.mock_policy import MockLLM

            result = MockLLM().complete(purpose=purpose, messages=messages, observation=observation)
            return result
        else:
            text, tokens_in, tokens_out, provider = self._live(messages)
            model = get_settings().llm_model
        if purpose in {"extract_facts", "phrase_question", "classify", "tool_step"}:
            try:
                parse_json(text)
            except Exception as exc:
                repair = list(messages) + [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": f"Reply with only a JSON object. Parse error: {exc}",
                    },
                ]
                if self.primary is not None:
                    text, tin2, tout2, provider = self._from_transport(repair)
                else:
                    text, tin2, tout2, provider = self._live(repair)
                tokens_in += tin2
                tokens_out += tout2
        latency_ms = int((time.perf_counter() - started) * 1000)
        return LLMResult(text, tokens_in, tokens_out, latency_ms, model, provider)

    def _from_transport(self, messages: list[dict]) -> tuple[str, int, int, str]:
        try:
            text, tokens_in, tokens_out = self._retry(self.primary, messages)
            return text, tokens_in, tokens_out, "primary"
        except Exception:
            if self.fallback is None:
                raise
            text, tokens_in, tokens_out = self._retry(self.fallback, messages)
            return text, tokens_in, tokens_out, "fallback"

    def _retry(self, fn, messages: list[dict]) -> tuple[str, int, int]:
        delay = 0.5
        last: Exception | None = None
        for attempt in range(3):
            try:
                return fn(messages)
            except Exception as exc:
                last = exc
                if attempt == 2:
                    break
                self.sleeper(delay)
                delay *= 2
        assert last is not None
        raise last

    def _live(self, messages: list[dict]) -> tuple[str, int, int, str]:
        settings = get_settings()
        try:
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: _openai_complete(settings.llm_base_url, settings.llm_api_key, settings.llm_model, msgs),
                messages,
            )
            return text, tokens_in, tokens_out, "primary"
        except Exception:
            if not (settings.llm_fallback_base_url and settings.llm_fallback_api_key):
                raise
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: _openai_complete(
                    settings.llm_fallback_base_url,
                    settings.llm_fallback_api_key,
                    settings.llm_fallback_model,
                    msgs,
                ),
                messages,
            )
            return text, tokens_in, tokens_out, "fallback"


def _openai_complete(base_url: str, api_key: str, model: str, messages: list[dict]) -> tuple[str, int, int]:
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key or "missing", timeout=60)
    response = client.chat.completions.create(model=model, temperature=0.1, messages=messages)
    text = response.choices[0].message.content or ""
    usage = response.usage
    tokens_in = usage.prompt_tokens if usage else max(1, len(json.dumps(messages)) // 4)
    tokens_out = usage.completion_tokens if usage else max(1, len(text) // 4)
    return text, tokens_in, tokens_out


_client: LLMClient | None = None


def get_llm() -> LLMClient:
    global _client
    if _client is None:
        _client = LLMClient()
    return _client


def reset_llm() -> None:
    global _client
    _client = None
