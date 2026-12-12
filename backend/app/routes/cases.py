from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.agent.loop import handle_user_message, rebuild_summary
from app.db import get_engine, session_scope
from app.ids import new_id
from app.learning import store_correction
from app.models import Case, Classification, Feedback, Message
from app.rbac import assert_can_read, can_read_case, user_from_token
from app.serialize import case_bundle
from app.timeutil import utcnow

router = APIRouter(prefix="/api")


class CreateCase(BaseModel):
    message: str


class PostMessage(BaseModel):
    content: str


class FeedbackIn(BaseModel):
    rating: int
    comment: str = ""
    correction: str = ""


class OverrideIn(BaseModel):
    type: str
    reason: str
    pattern: str = ""


def _open():
    return Session(get_engine(), expire_on_commit=False)


@router.post("/cases", status_code=201)
def create_case(body: CreateCase, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        case = Case(id=new_id("case"), title=body.message.strip()[:80] or "Untitled", requester_id=user.id)
        session.add(case)
        session.commit()
        handle_user_message(session, case.id, body.message, user)
        session.refresh(case)
        rebuild_summary(session, case)
        return case_bundle(session, case.id)


@router.get("/cases")
def list_cases(x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        rows = session.exec(select(Case).order_by(Case.updated_at.desc())).all()
        return [
            {
                "id": row.id,
                "title": row.title,
                "status": row.status,
                "updated_at": row.updated_at.isoformat(),
                "requester_id": row.requester_id,
            }
            for row in rows
            if can_read_case(user, row)
        ]


@router.get("/cases/{case_id}")
def get_case(case_id: str, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        case = session.get(Case, case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="not found")
        assert_can_read(user, case)
        return case_bundle(session, case.id)


@router.post("/cases/{case_id}/messages")
def post_message(case_id: str, body: PostMessage, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        case = session.get(Case, case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="not found")
        assert_can_read(user, case)
        handle_user_message(session, case.id, body.content, user)
        session.refresh(case)
        rebuild_summary(session, case)
        return case_bundle(session, case.id)


@router.post("/cases/{case_id}/feedback")
def post_feedback(case_id: str, body: FeedbackIn, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        case = session.get(Case, case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="not found")
        assert_can_read(user, case)
        if not 1 <= body.rating <= 5:
            raise HTTPException(status_code=400, detail="rating must be 1 to 5")
        session.add(
            Feedback(
                id=new_id("fb"),
                case_id=case.id,
                user_id=user.id,
                rating=body.rating,
                comment=body.comment,
                correction=body.correction,
            )
        )
        session.commit()
        if body.correction.strip():
            first = session.exec(select(Message).where(Message.case_id == case.id, Message.author_role == "user")).first()
            store_correction(
                session,
                pattern=first.content if first else case.title,
                wrong_decision="unspecified",
                right_decision="see reason",
                reason=body.correction,
                source_case_id=case.id,
            )
        return {"ok": True}


@router.post("/cases/{case_id}/classifications")
def override_classification(case_id: str, body: OverrideIn, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role not in {"pm", "admin"}:
            raise HTTPException(status_code=403, detail="forbidden")
        case = session.get(Case, case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="not found")
        previous = session.exec(
            select(Classification).where(Classification.case_id == case.id, Classification.superseded_by == "")
        ).all()
        previous_type = max(previous, key=lambda row: row.version).type if previous else "bug"
        version = 1 + max((row.version for row in previous), default=0)
        row = Classification(
            id=new_id("clf"),
            case_id=case.id,
            version=version,
            type=body.type,
            confidence=1.0,
            rationale=body.reason,
            evidence_refs_json="[]",
            alternatives_json="{}",
            would_change_if="a later human override",
            source="human",
            created_at=utcnow(),
        )
        session.add(row)
        session.commit()
        for item in previous:
            item.superseded_by = row.id
            session.add(item)
        session.commit()
        first = session.exec(
            select(Message).where(Message.case_id == case.id, Message.author_role == "user").order_by(Message.created_at)
        ).first()
        pattern = body.pattern.strip() or (first.content if first else case.title)
        store_correction(
            session,
            pattern=pattern,
            wrong_decision=previous_type,
            right_decision=body.type,
            reason=body.reason,
            source_case_id=case.id,
        )
        return case_bundle(session, case.id)


# Imported so session helpers stay available to tests that open the same engine.
_ = session_scope
