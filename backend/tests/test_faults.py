import json

from sqlmodel import select

from app.agent.loop import Ctx
from app.agent.tools.impl import tool_draft_prd, tool_run_tests
from app.agent.tools.registry import execute
from app.db import session_scope
from app.faults import save_fault
from app.models import AuditEvent, Case, Message, Patch, User

REQ = {"X-User-Token": "requester-token"}
ADMIN = {"X-User-Token": "admin-token"}
ENG = {"X-User-Token": "engineer-token"}


def _ctx(session, case_id: str) -> Ctx:
    case = session.get(Case, case_id)
    user = session.exec(select(User).where(User.role == "admin")).first()
    return Ctx(session=session, case=case, user=user, tools_ok=[])


def test_fault_api_is_admin_only(client):
    denied = client.post("/api/faults", headers=ENG, json={"mode": "provider_down"})
    assert denied.status_code == 403
    allowed = client.post(
        "/api/faults",
        headers=ADMIN,
        json={"mode": "tool_error", "tool_name": "read_code", "remaining": 1},
    )
    assert allowed.status_code == 200
    assert allowed.json()["mode"] == "tool_error"
    assert client.get("/api/faults", headers=ADMIN).json()["tool_name"] == "read_code"
    client.post("/api/faults", headers=ADMIN, json={"mode": "off"})


def test_named_tool_error_is_audited(client):
    created = client.post("/api/cases", headers=REQ, json={"message": "The dialer is very slow"})
    assert created.status_code == 201
    case_id = created.json()["case"]["id"]
    client.post("/api/faults", headers=ADMIN, json={"mode": "tool_error", "tool_name": "read_code"})
    with session_scope() as session:
        result = execute("read_code", {"path": "collections_app/dialer.py"}, _ctx(session, case_id))
        assert result.ok is False
        assert "Injected fault" in result.output
        faults = session.exec(select(AuditEvent).where(AuditEvent.case_id == case_id, AuditEvent.kind == "fault")).all()
        assert faults
        notes = session.exec(select(Message).where(Message.case_id == case_id, Message.author_role == "system")).all()
        assert any("read_code" in note.content for note in notes)
    client.post("/api/faults", headers=ADMIN, json={"mode": "off"})


def test_force_test_failure_appends_pytest_output(client):
    created = client.post("/api/cases", headers=REQ, json={"message": "Payments posted after 6:30 PM UTC are on the wrong business date."})
    case_id = created.json()["case"]["id"]
    client.post("/api/faults", headers=ADMIN, json={"mode": "force_test_failure"})
    with session_scope() as session:
        session.add(
            Patch(
                id="pat_force",
                case_id=case_id,
                attempt=1,
                hypothesis="fixed offset",
                relative_path="collections_app/settlement.py",
                function_name="business_date",
                new_snippet=(
                    "def business_date(posted_at, tz_name='Asia/Kolkata'):\n"
                    "    del tz_name\n"
                    "    if posted_at.tzinfo is not None:\n"
                    "        posted_at = posted_at.replace(tzinfo=None)\n"
                    "    return (posted_at + __import__('datetime').timedelta(hours=5)).date()\n"
                ),
                status="proposed",
            )
        )
        session.commit()
        result = tool_run_tests(_ctx(session, case_id), {})
        assert "test_passed=false" in result.output
        assert "04:30 UTC" in result.output
        patch = session.get(Patch, "pat_force")
        assert patch.test_passed is False
    client.post("/api/faults", headers=ADMIN, json={"mode": "off"})


def test_blank_prd_is_reasked_then_recorded(client):
    created = client.post("/api/cases", headers=REQ, json={"message": "We need an option to download reports"})
    case_id = created.json()["case"]["id"]
    with session_scope() as session:
        ctx = _ctx(session, case_id)
        first = tool_draft_prd(ctx, {"title": "CSV", "fields": {}, "decisions": []})
        assert first.ok is False
        assert "problem" in first.output
        second = tool_draft_prd(ctx, {"title": "CSV", "fields": {}, "decisions": []})
        assert second.ok is True
    bundle = client.get(f"/api/cases/{case_id}", headers=REQ).json()
    content = bundle["prds"][0]["versions"][0]["content"]
    assert content["problem"]["value"].startswith("open question")
    assert "problem" in content["open_questions"]["value"]
    assert content["problem"]["value"].strip()


def test_malformed_response_is_repaired(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/app.db")
    monkeypatch.setenv("LLM_MODE", "mock")
    from app.config import reset_settings
    from app.db import init_db, reset_engine
    from app.llm import LLMClient, reset_llm

    reset_settings()
    reset_engine()
    init_db()
    with session_scope() as session:
        save_fault(session, mode="llm_malformed", remaining=1)
    client = LLMClient(sleeper=lambda _seconds: None)
    result = client.complete(purpose="classify", messages=[{"role": "user", "content": "{}"}], observation={})
    payload = json.loads(result.text)
    assert payload["type"]
    with session_scope() as session:
        save_fault(session, mode="off")
    reset_llm()
    reset_settings()
    reset_engine()


def test_provider_down_uses_fallback_transport(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/app.db")
    monkeypatch.setenv("LLM_MODE", "mock")
    from app.config import reset_settings
    from app.db import init_db, reset_engine
    from app.llm import LLMClient

    reset_settings()
    reset_engine()
    init_db()
    with session_scope() as session:
        save_fault(session, mode="provider_down")
    calls = {"primary": 0, "fallback": 0}

    def primary(_messages):
        calls["primary"] += 1
        return '{"type":"bug"}', 1, 1

    def fallback(_messages):
        calls["fallback"] += 1
        return '{"type":"config_ops"}', 1, 1

    result = LLMClient(primary=primary, fallback=fallback, sleeper=lambda _seconds: None).complete(
        purpose="classify",
        messages=[{"role": "user", "content": "{}"}],
        observation={},
    )
    assert calls == {"primary": 0, "fallback": 1}
    assert result.provider == "fallback"
    assert "config_ops" in result.text
    with session_scope() as session:
        save_fault(session, mode="off")
    reset_settings()
    reset_engine()


def test_eval_budget_stops_after_the_limit(monkeypatch):
    from app.llm import EvalBudgetExceeded, note_eval_call, reset_eval_calls

    monkeypatch.setenv("EVAL_MAX_CALLS", "1")
    reset_eval_calls()
    note_eval_call()
    try:
        note_eval_call()
    except EvalBudgetExceeded:
        return
    raise AssertionError("budget should stop")
