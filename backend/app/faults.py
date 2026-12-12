"""Admin-controlled faults. Default mode is off, so tests and demos stay clean."""

from __future__ import annotations

import contextvars

from sqlalchemy.exc import OperationalError
from sqlmodel import Session

from app.models import FaultControl
from app.timeutil import utcnow

MODES = {"off", "force_test_failure", "llm_malformed", "tool_error", "provider_down"}
_case_id: contextvars.ContextVar[str] = contextvars.ContextVar("fault_case_id", default="")

FORCED_PYTEST = """
=================================== FAILURES ===================================
__________ test_dst_late_night_settlement_not_fixed_eastern_offset ___________

    def test_dst_late_night_settlement_not_fixed_eastern_offset():
>       assert got == date(2026, 7, 15)
E       AssertionError: assert datetime.date(2026, 7, 14) == datetime.date(2026, 7, 15)
E       America/New_York at 2026-07-15 04:30 UTC is 2026-07-15 in EDT (UTC-4).
E       A fixed UTC-5 offset, or adding a constant number of hours, lands on 2026-07-14.

tests/spec/test_business_date_expected.py:52: AssertionError
=========================== short test summary info ============================
FAILED tests/spec/test_business_date_expected.py::test_dst_late_night_settlement_not_fixed_eastern_offset
"""


def bind_case(case_id: str):
    return _case_id.set(case_id or "")


def reset_case(token) -> None:
    _case_id.reset(token)


def snapshot() -> dict:
    try:
        from app.db import session_scope

        with session_scope() as session:
            row = session.get(FaultControl, "current")
            if row is None:
                return {"mode": "off", "tool_name": "", "remaining": 0}
            return {"mode": row.mode, "tool_name": row.tool_name, "remaining": row.remaining}
    except OperationalError:
        return {"mode": "off", "tool_name": "", "remaining": 0}


def save_fault(session: Session, *, mode: str, tool_name: str = "", remaining: int = 0) -> FaultControl:
    if mode not in MODES:
        raise ValueError("unknown fault mode")
    row = session.get(FaultControl, "current")
    if row is None:
        row = FaultControl(id="current")
    row.mode = mode
    row.tool_name = tool_name if mode == "tool_error" else ""
    row.remaining = max(0, int(remaining)) if mode == "llm_malformed" else 0
    row.updated_at = utcnow()
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def public_fault(row: FaultControl | None) -> dict:
    if row is None:
        return {"mode": "off", "tool_name": "", "remaining": 0}
    return {"mode": row.mode, "tool_name": row.tool_name, "remaining": row.remaining}


def consume_llm_malformed() -> bool:
    try:
        from app.db import session_scope

        with session_scope() as session:
            row = session.get(FaultControl, "current")
            if row is None or row.mode != "llm_malformed" or row.remaining <= 0:
                return False
            row.remaining -= 1
            if row.remaining <= 0:
                row.mode = "off"
            row.updated_at = utcnow()
            session.add(row)
            session.commit()
            return True
    except OperationalError:
        return False


def provider_down_active() -> bool:
    return snapshot().get("mode") == "provider_down"


def force_test_failure_active() -> bool:
    return snapshot().get("mode") == "force_test_failure"


def tool_error_message(tool_name: str) -> str:
    state = snapshot()
    if state.get("mode") != "tool_error":
        return ""
    named = state.get("tool_name") or ""
    if named and named != tool_name:
        return ""
    target = named or tool_name
    return f"Injected fault: {target} raised before it ran."


def record_fault(message: str, detail: dict) -> None:
    case_id = _case_id.get()
    if not case_id:
        return
    from app.audit import record
    from app.db import session_scope
    from app.models import Case
    from app.notify import add_message

    with session_scope() as session:
        case = session.get(Case, case_id)
        record(
            session,
            case_id=case_id,
            kind="fault",
            actor="fault",
            tool_name=str(detail.get("mode") or "fault_injection"),
            input_obj=detail,
            output_obj={"message": message},
        )
        if case is not None:
            add_message(session, case, "system", message)
            session.add(case)
            session.commit()
