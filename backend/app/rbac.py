from __future__ import annotations

from fastapi import Header, HTTPException
from sqlmodel import Session, select

from app.models import Case, User

PATCH_ROLES = {"engineer", "admin"}
PRD_ROLES = {"pm", "admin"}
RULE_ROLES = {"admin"}
STAFF = {"pm", "engineer", "admin"}


def user_from_token(session: Session, token: str | None) -> User:
    if not token:
        raise HTTPException(status_code=401, detail="unauthorized")
    user = session.exec(select(User).where(User.token == token)).first()
    if user is None:
        raise HTTPException(status_code=401, detail="unauthorized")
    return user


def require_user(session: Session, x_user_token: str | None = Header(default=None)) -> User:
    return user_from_token(session, x_user_token)


def can_read_case(user: User, case: Case) -> bool:
    if user.role in STAFF:
        return True
    return case.requester_id == user.id


def assert_can_read(user: User, case: Case) -> None:
    if not can_read_case(user, case):
        raise HTTPException(status_code=403, detail="forbidden")


def can_decide(role: str, kind: str) -> bool:
    if role == "admin":
        return True
    if kind == "patch":
        return role == "engineer"
    if kind == "prd":
        return role == "pm"
    if kind == "rule_change":
        return False
    return False


def assert_staff(user: User) -> None:
    if user.role not in STAFF:
        raise HTTPException(status_code=403, detail="forbidden")
