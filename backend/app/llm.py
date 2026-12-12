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


def scrub(text: str) -> str:
    return re.sub(r"gsk_[A-Za-z0-9]+", "[redacted]", text or "")


def parse_json(text: str) -> dict:
    raw = scrub(text).strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(raw[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("JSON value must be an object")
    return data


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
            model = _model_for(purpose)
            text, tokens_in, tokens_out, provider = self._live(messages, model)
        if purpose in {"extract_facts", "phrase_question", "classify", "check_contradiction", "tool_step"}:
            try:
                parse_json(text)
            except Exception as exc:
                repair = list(messages) + [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": "Reply with only one JSON object and no markdown. Parse error: "
                        + scrub(str(exc))[:300],
                    },
                ]
                if self.primary is not None:
                    text, tin2, tout2, provider = self._from_transport(repair)
                else:
                    text, tin2, tout2, provider = self._live(repair, model)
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
        for attempt in range(5):
            try:
                return fn(messages)
            except Exception as exc:
                last = exc
                status = getattr(exc, "status_code", None)
                if status is not None and status < 500 and status != 429:
                    raise
                if attempt == 4:
                    break
                self.sleeper(_retry_delay(exc, attempt, delay))
                delay = min(delay * 2, 20)
        assert last is not None
        raise last

    def _live(self, messages: list[dict], model: str) -> tuple[str, int, int, str]:
        settings = get_settings()
        try:
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: _openai_complete(settings.llm_base_url, settings.llm_api_key, model, msgs),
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


FAST_PURPOSES = {"extract_facts", "phrase_question", "classify", "check_contradiction"}


def _model_for(purpose: str) -> str:
    settings = get_settings()
    if purpose in FAST_PURPOSES and settings.llm_fast_model:
        return settings.llm_fast_model
    return settings.llm_model


def _retry_delay(exc: Exception, attempt: int, fallback: float) -> float:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or {}
    retry_after = 0.0
    try:
        retry_after = float(headers.get("retry-after") or headers.get("Retry-After") or 0)
    except (TypeError, ValueError):
        retry_after = 0.0
    status = getattr(exc, "status_code", None)
    if status == 429 or type(exc).__name__ == "RateLimitError":
        return max(retry_after, min(2 ** (attempt + 1), 30))
    return max(fallback, 0.2)



def _recover_tool_generation(exc: Exception) -> str | None:
    body = getattr(exc, "body", None) or {}
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except json.JSONDecodeError:
            body = {}
    if not isinstance(body, dict):
        return None
    error = body.get("error") if isinstance(body.get("error"), dict) else body
    failed = error.get("failed_generation") if isinstance(error, dict) else None
    if not failed:
        return None
    try:
        data = json.loads(failed) if isinstance(failed, str) else failed
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    if "tool" in data:
        return json.dumps(data)
    if "name" in data:
        arguments = data.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError:
                arguments = {}
        return json.dumps({"thought": "", "tool": data["name"], "arguments": arguments})
    return None


def _openai_complete(base_url: str, api_key: str, model: str, messages: list[dict]) -> tuple[str, int, int]:
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key or "missing", timeout=90)
    try:
        response = client.chat.completions.create(
            model=model,
            temperature=0.1,
            messages=messages,
            max_tokens=900,
            response_format={"type": "json_object"},
            extra_body={"reasoning_effort": "low"},
        )
    except Exception as exc:
        recovered = _recover_tool_generation(exc)
        if recovered is not None:
            return recovered, max(1, len(json.dumps(messages)) // 4), max(1, len(recovered) // 4)
        if "response_format" not in scrub(str(exc)).lower() and "json" not in scrub(str(exc)).lower():
            raise
        response = client.chat.completions.create(model=model, temperature=0.1, messages=messages, max_tokens=900)
    message = response.choices[0].message
    text = message.content or ""
    if not text:
        text = str(getattr(message, "reasoning", "") or "")
    tool_calls = getattr(message, "tool_calls", None) or []
    if tool_calls:
        call = tool_calls[0]
        name = call.function.name
        try:
            arguments = json.loads(call.function.arguments or "{}")
        except json.JSONDecodeError:
            arguments = {}
        if name == "act" and isinstance(arguments, dict) and arguments.get("tool"):
            text = json.dumps(arguments)
        else:
            text = json.dumps({"thought": "", "tool": name, "arguments": arguments})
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
