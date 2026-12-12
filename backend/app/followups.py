from __future__ import annotations

from datetime import datetime, timedelta

from sqlmodel import Session, select

from app.agent.reproduce import business_date_check, dashboard_check
from app.agent.state import transition
from app.models import Approval, Case, Message, Notification, Ticket
from app.notify import add_message, add_notification
from app.timeutil import utcnow


def _unread(session: Session, case_id: str, role: str, kind: str) -> bool:
    row = session.exec(
        select(Notification).where(
            Notification.case_id == case_id,
            Notification.role == role,
            Notification.kind == kind,
            Notification.read == False,  # noqa: E712
        )
    ).first()
    return row is not None


def scan(session: Session, *, now: datetime, stale_after_seconds: int) -> dict:
    cutoff = now - timedelta(seconds=stale_after_seconds)
    created = 0
    tickets = session.exec(select(Ticket)).all()
    for ticket in tickets:
        if ticket.status not in {"open", "in_progress", "blocked"}:
            continue
        if ticket.updated_at > cutoff:
            continue
        if _unread(session, ticket.case_id, ticket.assignee_role, "follow_up"):
            continue
        add_notification(
            session,
            role=ticket.assignee_role,
            case_id=ticket.case_id,
            kind="follow_up",
            message=f"Ticket {ticket.id} is stale ({ticket.status}).",
        )
        case = session.get(Case, ticket.case_id)
        if case and not _unread(session, ticket.case_id, "requester", "progress"):
            add_notification(
                session,
                role="requester",
                case_id=ticket.case_id,
                kind="progress",
                message=f"Still waiting on ticket {ticket.title}.",
            )
            add_message(session, case, "system", f"Progress: ticket {ticket.title} is still {ticket.status}.")
        created += 1
    approvals = session.exec(select(Approval).where(Approval.status == "pending")).all()
    for approval in approvals:
        if approval.created_at > cutoff:
            continue
        if _unread(session, approval.case_id, approval.required_role, "approval_needed"):
            continue
        add_notification(
            session,
            role=approval.required_role,
            case_id=approval.case_id,
            kind="approval_needed",
            message=f"Approval {approval.id} is still pending.",
        )
        created += 1
    cases = session.exec(select(Case).where(Case.status == "gathering")).all()
    for case in cases:
        messages = session.exec(select(Message).where(Message.case_id == case.id).order_by(Message.created_at)).all()
        if not messages or messages[-1].author_role != "assistant" or messages[-1].created_at > cutoff:
            continue
        if _unread(session, case.id, "requester", "follow_up"):
            continue
        add_notification(
            session,
            role="requester",
            case_id=case.id,
            kind="follow_up",
            message="A question is still unanswered.",
        )
        created += 1
    return {"notifications_created": created, "reopened": 0, "confirmations": 0}


def on_ticket_done(session: Session, ticket: Ticket) -> str:
    case = session.get(Case, ticket.case_id)
    if ticket.validation_check in {"dashboard_total", "business_date"}:
        output = dashboard_check() if ticket.validation_check == "dashboard_total" else business_date_check()
        if "verdict=mismatch" in output:
            ticket.status = "open"
            ticket.updated_at = utcnow()
            session.add(ticket)
            if case and case.status != "reopened":
                try:
                    transition(case, "reopened")
                except ValueError:
                    case.status = "reopened"
                case.resolution = output
                session.add(case)
            session.commit()
            if case:
                add_message(session, case, "system", f"Reopened: the original check still fails.\n{output}")
                add_notification(
                    session,
                    role="requester",
                    case_id=case.id,
                    kind="confirm_resolution",
                    message="The original check failed, so the case was reopened.",
                )
            return "reopened"
    ticket.status = "pending_confirmation"
    ticket.updated_at = utcnow()
    session.add(ticket)
    session.commit()
    if case:
        add_notification(
            session,
            role="requester",
            user_id=case.requester_id,
            case_id=case.id,
            kind="confirm_resolution",
            message=f"Please confirm whether {ticket.title} solves the original request.",
        )
        add_message(session, case, "assistant", f"Ticket {ticket.title} is marked done. Does this solve the original request?")
    return "pending_confirmation"


def confirm_ticket(session: Session, ticket: Ticket, accepted: bool) -> None:
    case = session.get(Case, ticket.case_id)
    if not accepted:
        ticket.status = "open"
        ticket.updated_at = utcnow()
        session.add(ticket)
        if case and case.status != "reopened":
            try:
                transition(case, "reopened")
            except ValueError:
                case.status = "reopened"
            case.resolution = "Requester said the resolution does not address the original problem."
            session.add(case)
            session.commit()
            add_message(session, case, "system", case.resolution)
        else:
            session.commit()
        return
    ticket.status = "done"
    ticket.updated_at = utcnow()
    session.add(ticket)
    session.commit()
    if case is None:
        return
    siblings = session.exec(select(Ticket).where(Ticket.case_id == case.id)).all()
    if all(item.status == "done" for item in siblings) and case.status == "in_progress":
        transition(case, "resolved")
        case.resolution = "Requester confirmed the tickets address the original request."
        session.add(case)
        session.commit()
