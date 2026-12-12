from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.audit import record
from app.db import get_engine
from app.followups import scan
from app.knowledge import retrieve
from app.faults import MODES, public_fault, save_fault
from app.models import Approval, AuditEvent, Case, FaultControl, Notification
from app.rbac import STAFF, assert_can_read, user_from_token
from app.serialize import dump
from app.timeutil import utcnow

router = APIRouter(prefix="/api")


class TickIn(BaseModel):
    stale_after_seconds: int = 0


def _open():
    return Session(get_engine(), expire_on_commit=False)


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/whoami")
def whoami(x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        return {"id": user.id, "name": user.name, "role": user.role}


@router.get("/audit")
def audit(case_id: str = "", x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if case_id:
            case = session.get(Case, case_id)
            if case is None:
                raise HTTPException(status_code=404, detail="not found")
            assert_can_read(user, case)
            rows = session.exec(select(AuditEvent).where(AuditEvent.case_id == case_id).order_by(AuditEvent.created_at)).all()
        else:
            if user.role not in STAFF:
                raise HTTPException(status_code=403, detail="forbidden")
            rows = session.exec(select(AuditEvent).order_by(AuditEvent.created_at)).all()
        return [dump(row) for row in rows]


@router.get("/metrics")
def metrics(x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role not in STAFF:
            raise HTTPException(status_code=403, detail="forbidden")
        cases = session.exec(select(Case)).all()
        by_status: dict[str, int] = {}
        for case in cases:
            by_status[case.status] = by_status.get(case.status, 0) + 1
        events = session.exec(select(AuditEvent)).all()
        llm = [row for row in events if row.kind == "llm_call"]
        tools = [row for row in events if row.kind == "tool_call"]
        pending = session.exec(select(Approval).where(Approval.status == "pending")).all()
        latency = [row.latency_ms for row in llm]
        return {
            "cases_total": len(cases),
            "by_status": by_status,
            "llm_calls": len(llm),
            "tokens_in": sum(row.tokens_in for row in llm),
            "tokens_out": sum(row.tokens_out for row in llm),
            "cost_usd": round(sum(row.cost_usd for row in llm), 6),
            "avg_latency_ms": int(sum(latency) / len(latency)) if latency else 0,
            "tool_calls": len(tools),
            "approvals_pending": len(pending),
        }


@router.get("/notifications")
def notifications(x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        rows = session.exec(select(Notification).order_by(Notification.created_at.desc())).all()
        visible = [row for row in rows if row.role == user.role or row.user_id == user.id]
        return [dump(row) for row in visible]


@router.post("/notifications/{notification_id}/read")
def mark_read(notification_id: str, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        row = session.get(Notification, notification_id)
        if row is None:
            raise HTTPException(status_code=404, detail="not found")
        if row.role != user.role and row.user_id != user.id:
            raise HTTPException(status_code=403, detail="forbidden")
        row.read = True
        session.add(row)
        session.commit()
        return dump(row)


class FaultIn(BaseModel):
    mode: str
    tool_name: str = ""
    remaining: int = 1


@router.get("/faults")
def get_fault(x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role != "admin":
            raise HTTPException(status_code=403, detail="forbidden")
        return public_fault(session.get(FaultControl, "current"))


@router.post("/faults")
def set_fault(body: FaultIn, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role != "admin":
            raise HTTPException(status_code=403, detail="forbidden")
        if body.mode not in MODES:
            raise HTTPException(status_code=400, detail="unknown fault mode")
        if body.mode == "tool_error" and not body.tool_name.strip():
            raise HTTPException(status_code=400, detail="tool_error needs tool_name")
        row = save_fault(session, mode=body.mode, tool_name=body.tool_name.strip(), remaining=body.remaining)
        record(
            session,
            case_id="",
            kind="fault",
            actor=user.id,
            tool_name="fault_control",
            input_obj=public_fault(row),
            output_obj={"message": f"Fault mode set to {row.mode}."},
        )
        return public_fault(row)


@router.post("/followups/tick")
def followups_tick(body: TickIn, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role not in STAFF:
            raise HTTPException(status_code=403, detail="forbidden")
        result = scan(session, now=utcnow(), stale_after_seconds=body.stale_after_seconds)
        record(session, kind="tool_call", actor=user.id, tool_name="followups.tick", output_obj=result)
        return result


@router.get("/knowledge")
def knowledge(q: str = "", x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role not in STAFF:
            raise HTTPException(status_code=403, detail="forbidden")
        return retrieve(session, q)
