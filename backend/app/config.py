from __future__ import annotations

import os
from dataclasses import dataclass

from app.paths import REPO_ROOT


def load_dotenv_file() -> None:
    path = REPO_ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Settings:
    llm_mode: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    llm_fast_model: str
    llm_fallback_base_url: str
    llm_fallback_api_key: str
    llm_fallback_model: str
    database_url: str
    followup_interval_seconds: int
    followup_stale_seconds: int
    max_questions: int
    classify_stop: float
    max_steps_per_turn: int
    max_agent_steps: int


def load_settings() -> Settings:
    load_dotenv_file()
    return Settings(
        llm_mode=os.environ.get("LLM_MODE", "mock"),
        llm_base_url=os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1"),
        llm_api_key=os.environ.get("LLM_API_KEY", ""),
        llm_model=os.environ.get("LLM_MODEL", "openai/gpt-oss-20b"),
        llm_fast_model=os.environ.get("LLM_FAST_MODEL", "openai/gpt-oss-20b"),
        llm_fallback_base_url=os.environ.get(
            "LLM_FALLBACK_BASE_URL",
            "https://generativelanguage.googleapis.com/v1beta/openai/",
        ),
        llm_fallback_api_key=os.environ.get("LLM_FALLBACK_API_KEY", ""),
        llm_fallback_model=os.environ.get("LLM_FALLBACK_MODEL", "gemini-3.5-flash-lite"),
        database_url=os.environ.get("DATABASE_URL", "sqlite:///./data/app.db"),
        followup_interval_seconds=int(os.environ.get("FOLLOWUP_INTERVAL_SECONDS", "300")),
        followup_stale_seconds=int(os.environ.get("FOLLOWUP_STALE_SECONDS", "86400")),
        max_questions=int(os.environ.get("MAX_QUESTIONS", "5")),
        classify_stop=float(os.environ.get("CLASSIFY_CONFIDENCE_STOP", "0.75")),
        max_steps_per_turn=int(os.environ.get("MAX_STEPS_PER_TURN", "12")),
        max_agent_steps=int(os.environ.get("MAX_AGENT_STEPS", "30")),
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def reset_settings() -> None:
    global _settings
    _settings = None
