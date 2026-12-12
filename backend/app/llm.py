from __future__ import annotations

import json
import os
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
    fallback_reason: str = ""


def scrub(text: str) -> str:
    cleaned = re.sub(r"gsk_[A-Za-z0-9]+", "[redacted]", text or "")
    cleaned = re.sub(r"AIza[0-9A-Za-z_\-]+", "[redacted]", cleaned)
    return cleaned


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


JSON_PURPOSES = {"extract_facts", "phrase_question", "classify", "check_contradiction", "tool_step"}
_eval_calls = 0


class EvalBudgetExceeded(RuntimeError):
    pass


def reset_eval_calls() -> None:
    global _eval_calls
    _eval_calls = 0


def note_eval_call() -> None:
    raw = os.environ.get("EVAL_MAX_CALLS") or ""
    if not raw or raw == "0":
        return
    global _eval_calls
    _eval_calls += 1
    if _eval_calls > int(raw):
        raise EvalBudgetExceeded(f"eval call budget {raw} reached")


class LLMClient:
    def __init__(self, primary=None, fallback=None, sleeper=None):
        self.primary = primary
        self.fallback = fallback
        self.sleeper = sleeper or time.sleep

    def complete(self, *, purpose: str, messages: list[dict], observation: dict) -> LLMResult:
        self._pace()
        started = time.perf_counter()
        text, tokens_in, tokens_out, provider, model = self._produce(purpose, messages, observation)
        if self._corrupt_if_faulted():
            text = "INJECTED MALFORMED {not json"
        if purpose in JSON_PURPOSES:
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
                text, tin2, tout2, provider, model = self._produce(purpose, repair, observation)
                tokens_in += tin2
                tokens_out += tout2
        latency_ms = int((time.perf_counter() - started) * 1000)
        return LLMResult(text, tokens_in, tokens_out, latency_ms, model, provider, getattr(self, "_fallback_reason", ""))

    def _pace(self) -> None:
        raw = os.environ.get("EVAL_PACE_SECONDS") or ""
        if not raw or get_settings().llm_mode != "live":
            return
        try:
            seconds = float(raw)
        except ValueError:
            return
        if seconds > 0:
            self.sleeper(seconds)

    def _corrupt_if_faulted(self) -> bool:
        from app.faults import consume_llm_malformed, record_fault

        if not consume_llm_malformed():
            return False
        record_fault(
            "Injected fault: the model response was malformed so JSON repair can run.",
            {"mode": "llm_malformed"},
        )
        return True

    def _produce(self, purpose: str, messages: list[dict], observation: dict) -> tuple[str, int, int, str, str]:
        from app.faults import provider_down_active, record_fault

        note_eval_call()
        if provider_down_active():
            record_fault(
                "Injected fault: the primary provider is down, so this call uses the fallback.",
                {"mode": "provider_down"},
            )
            self._fallback_reason = "injected provider_down"
            if self.fallback is not None or self.primary is not None:
                if self.fallback is None:
                    raise RuntimeError("injected provider_down")
                text, tokens_in, tokens_out = self._retry(self.fallback, messages)
                return text, tokens_in, tokens_out, "fallback", "transport"
            settings = get_settings()
            if settings.llm_mode != "live" or not (settings.llm_fallback_base_url and settings.llm_fallback_api_key):
                raise RuntimeError("injected provider_down")
            self._active_model = settings.llm_fallback_model
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: _openai_complete(
                    settings.llm_fallback_base_url,
                    settings.llm_fallback_api_key,
                    settings.llm_fallback_model,
                    msgs,
                    max_tokens=_max_tokens(purpose),
                ),
                messages,
            )
            return text, tokens_in, tokens_out, "fallback", settings.llm_fallback_model
        if self.primary is not None:
            text, tokens_in, tokens_out, provider = self._from_transport(messages)
            return text, tokens_in, tokens_out, provider, "transport"
        if get_settings().llm_mode != "live":
            from app.agent.mock_policy import MockLLM

            result = MockLLM().complete(purpose=purpose, messages=messages, observation=observation)
            return result.text, result.tokens_in, result.tokens_out, result.provider, result.model
        model = _model_for(purpose)
        text, tokens_in, tokens_out, provider = self._live(messages, model, _max_tokens(purpose))
        return text, tokens_in, tokens_out, provider, getattr(self, "_active_model", model)

    def _from_transport(self, messages: list[dict]) -> tuple[str, int, int, str]:
        try:
            text, tokens_in, tokens_out = self._retry(self.primary, messages)
            return text, tokens_in, tokens_out, "primary"
        except Exception:
            if self.fallback is None:
                raise
            text, tokens_in, tokens_out = self._retry(self.fallback, messages)
            return text, tokens_in, tokens_out, "fallback"

    def _retry(self, fn, messages: list[dict], *, raise_quota: bool = False) -> tuple[str, int, int]:
        delay = 0.5
        last: Exception | None = None
        for attempt in range(5):
            try:
                return fn(messages)
            except Exception as exc:
                last = exc
                status = getattr(exc, "status_code", None)
                if raise_quota and _is_quota_error(exc):
                    raise
                if status is not None and status < 500 and status != 429:
                    raise
                if attempt == 4:
                    break
                self.sleeper(_retry_delay(exc, attempt, delay))
                delay = min(delay * 2, 20)
        assert last is not None
        raise last

    def _live(self, messages: list[dict], model: str, max_tokens: int) -> tuple[str, int, int, str]:
        settings = get_settings()
        self._fallback_reason = ""

        def call(base_url: str, api_key: str, model_name: str):
            return _openai_complete(base_url, api_key, model_name, messages, max_tokens=max_tokens)

        fallback_ready = bool(settings.llm_fallback_base_url and settings.llm_fallback_api_key)
        if fallback_ready and not primary_available():
            self._fallback_reason = "primary cooldown after quota error"
            self._active_model = settings.llm_fallback_model
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: call(settings.llm_fallback_base_url, settings.llm_fallback_api_key, settings.llm_fallback_model),
                messages,
            )
            return text, tokens_in, tokens_out, "fallback"
        try:
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: call(settings.llm_base_url, settings.llm_api_key, model),
                messages,
                raise_quota=fallback_ready,
            )
            self._active_model = model
            return text, tokens_in, tokens_out, "primary"
        except Exception as exc:
            if not (fallback_ready and _is_quota_error(exc)):
                raise
            note_primary_cooldown(_cooldown_seconds(exc))
            self._fallback_reason = scrub(str(exc))[:240]
            self._active_model = settings.llm_fallback_model
            text, tokens_in, tokens_out = self._retry(
                lambda msgs: call(settings.llm_fallback_base_url, settings.llm_fallback_api_key, settings.llm_fallback_model),
                messages,
            )
            return text, tokens_in, tokens_out, "fallback"



MAX_TOKENS = {
    "extract_facts": 350,
    "phrase_question": 180,
    "classify": 500,
    "check_contradiction": 220,
    "tool_step": 1400,
}
_primary_down_until = 0.0


def _max_tokens(purpose: str) -> int:
    return MAX_TOKENS.get(purpose, 700)


def primary_available() -> bool:
    return time.time() >= _primary_down_until


def note_primary_cooldown(seconds: float) -> None:
    global _primary_down_until
    _primary_down_until = max(_primary_down_until, time.time() + max(1.0, seconds))


def _is_quota_error(exc: Exception) -> bool:
    status = getattr(exc, "status_code", None)
    text = scrub(str(exc)).lower()
    if status == 429:
        return True
    return "rate_limit" in text or "tokens per day" in text or "quota" in text


def _cooldown_seconds(exc: Exception) -> int:
    text = scrub(str(exc))
    minutes = re.search(r"try again in (\d+)m", text)
    seconds = re.search(r"try again in (?:\d+m)?(\d+(?:\.\d+)?)s", text)
    total = 0
    if minutes:
        total += int(minutes.group(1)) * 60
    if seconds:
        total += int(float(seconds.group(1)))
    return total + 5 if total else 900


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


def _openai_complete(base_url: str, api_key: str, model: str, messages: list[dict], max_tokens: int = 700) -> tuple[str, int, int]:
    from openai import OpenAI

    client = OpenAI(base_url=base_url, api_key=api_key or "missing", timeout=90)
    try:
        kwargs = {
            "model": model,
            "temperature": 0.1,
            "messages": messages,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
        }
        if "groq.com" in (base_url or ""):
            kwargs["extra_body"] = {"reasoning_effort": "low"}
        response = client.chat.completions.create(**kwargs)
    except Exception as exc:
        recovered = _recover_tool_generation(exc)
        if recovered is not None:
            return recovered, max(1, len(json.dumps(messages)) // 4), max(1, len(recovered) // 4)
        if "response_format" not in scrub(str(exc)).lower() and "json" not in scrub(str(exc)).lower():
            raise
        response = client.chat.completions.create(model=model, temperature=0.1, messages=messages, max_tokens=max_tokens)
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
