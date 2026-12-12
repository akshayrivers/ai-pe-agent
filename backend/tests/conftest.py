import pytest


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'app.db'}")
    monkeypatch.setenv("LLM_MODE", "mock")
    monkeypatch.setenv("FOLLOWUP_INTERVAL_SECONDS", "999999")
    from app.config import reset_settings
    from app.db import reset_engine
    from app.llm import reset_llm

    reset_settings()
    reset_engine()
    reset_llm()
    from app.main import app
    from fastapi.testclient import TestClient

    with TestClient(app) as test_client:
        yield test_client
