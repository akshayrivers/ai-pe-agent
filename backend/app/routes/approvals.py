from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.agent.state import transition
from app.audit import record
from app.db import get_engine
from app.learning import store_correction
from app.models import Approval, Case, Decision, Patch, Prd, PrRecord
from app.notify import add_notification
from app.rbac import STAFF, can_decide, user_from_token
from app.timeutil import utcnow

router = APIRouter(prefix="/api")


class DecideIn(BaseModel):
    decision: str
    comment: str = ""


def _open():
    return Session(get_engine(), expire_on_commit=False)


@router.get("/approvals")
def list_approvals(status: str = "pending", x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role not in STAFF:
            raise HTTPException(status_code=403, detail="forbidden")
        rows = session.exec(select(Approval).where(Approval.status == status)).all()
        visible = [row for row in rows if can_decide(user.role, row.kind)]
        return [
            {
                "id": row.id,
                "case_id": row.case_id,
                "kind": row.kind,
                "target_id": row.target_id,
                "status": row.status,
                "required_role": row.required_role,
                "summary": row.summary,
                "created_at": row.created_at.isoformat(),
            }
            for row in visible
        ]


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: str, body: DecideIn, x_user_token: str | None = Header(default=None)):
    if body.decision not in {"approved", "rejected"}:
        raise HTTPException(status_code=400, detail="decision must be approved or rejected")
    with _open() as session:
        user = user_from_token(session, x_user_token)
        approval = session.get(Approval, approval_id)
        if approval is None:
            raise HTTPException(status_code=404, detail="not found")
        if not can_decide(user.role, approval.kind):
            raise HTTPException(status_code=403, detail="forbidden")
        if body.decision == "rejected" and not body.comment.strip():
            raise HTTPException(status_code=400, detail="comment required")
        approval.status = body.decision
        approval.decided_by = user.id
        approval.comment = body.comment
        approval.decided_at = utcnow()
        session.add(approval)
        case = session.get(Case, approval.case_id)
        if approval.kind == "prd":
            prd = session.get(Prd, approval.target_id)
            if prd:
                prd.status = "approved" if body.decision == "approved" else "rejected"
                session.add(prd)
            if body.decision == "approved":
                for decision in session.exec(select(Decision).where(Decision.prd_id == approval.target_id)).all():
                    if decision.tag == "confirmed":
                        decision.locked = True
                        decision.approver = user.id
                        decision.approved_at = utcnow()
                        session.add(decision)
                if case and case.status == "awaiting_approval":
                    transition(case, "in_progress")
                    session.add(case)
            elif case and case.status == "awaiting_approval":
                transition(case, "drafting_prd")
                session.add(case)
        elif approval.kind == "patch":
            pr = session.get(PrRecord, approval.target_id)
            patch = session.get(Patch, pr.patch_id) if pr else None
            if body.decision == "approved":
                if pr:
                    pr.status = "approved"
                    session.add(pr)
                if patch:
                    patch.status = "approved"
                    session.add(patch)
                if case and case.status == "awaiting_approval":
                    transition(case, "in_progress")
                    session.add(case)
            else:
                if pr:
                    pr.status = "rejected"
                    session.add(pr)
                if patch:
                    patch.status = "rejected"
                    session.add(patch)
                if case and case.status == "awaiting_approval":
                    transition(case, "investigating")
                    session.add(case)
                store_correction(
                    session,
                    pattern=patch.hypothesis if patch else approval.summary,
                    wrong_decision="patch accepted",
                    right_decision="patch rejected",
                    reason=body.comment,
                    source_case_id=approval.case_id,
                )
        if case:
            add_notification(
                session,
                role="requester",
                user_id=case.requester_id,
                case_id=case.id,
                kind="progress",
                message=f"{approval.kind} {body.decision}: {body.comment or approval.summary}",
            )
        session.commit()
        record(
            session,
            case_id=approval.case_id,
            kind="transition",
            actor=user.id,
            tool_name="decide",
            input_obj={"approval_id": approval.id, "decision": body.decision},
            output_obj={"status": case.status if case else ""},
        )
        return {
            "id": approval.id,
            "status": approval.status,
            "case_status": case.status if case else "",
        }
