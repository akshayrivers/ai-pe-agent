from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from app.db import get_engine
from app.followups import confirm_ticket, on_ticket_done
from app.models import Case, Ticket
from app.rbac import STAFF, assert_can_read, can_read_case, user_from_token
from app.serialize import dump

router = APIRouter(prefix="/api")


class TicketPatch(BaseModel):
    status: str | None = None
    blocker: str | None = None


class ConfirmIn(BaseModel):
    accepted: bool


def _open():
    return Session(get_engine(), expire_on_commit=False)


@router.get("/tickets")
def list_tickets(x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        rows = session.exec(select(Ticket)).all()
        visible = []
        for ticket in rows:
            case = session.get(Case, ticket.case_id)
            if case and can_read_case(user, case):
                visible.append(dump(ticket))
        return visible


@router.patch("/tickets/{ticket_id}")
def patch_ticket(ticket_id: str, body: TicketPatch, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        if user.role not in STAFF:
            raise HTTPException(status_code=403, detail="forbidden")
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail="not found")
        if body.blocker is not None:
            ticket.blocker = body.blocker
        if body.status:
            ticket.status = body.status
        session.add(ticket)
        session.commit()
        if body.status == "done":
            on_ticket_done(session, ticket)
            session.refresh(ticket)
        return dump(ticket)


@router.post("/tickets/{ticket_id}/confirm")
def confirm(ticket_id: str, body: ConfirmIn, x_user_token: str | None = Header(default=None)):
    with _open() as session:
        user = user_from_token(session, x_user_token)
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            raise HTTPException(status_code=404, detail="not found")
        case = session.get(Case, ticket.case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="not found")
        if user.role != "admin" and not (user.role == "requester" and case.requester_id == user.id):
            raise HTTPException(status_code=403, detail="forbidden")
        assert_can_read(user, case)
        confirm_ticket(session, ticket, body.accepted)
        session.refresh(ticket)
        return dump(ticket)
