from sqlmodel import Session

from app.ids import new_id
from app.models import Message, Notification
from app.timeutil import utcnow


def add_notification(
    session: Session,
    *,
    role: str,
    message: str,
    case_id: str = "",
    kind: str = "follow_up",
    user_id: str = "",
) -> Notification:
    row = Notification(
        id=new_id("ntf"),
        role=role,
        user_id=user_id,
        case_id=case_id,
        kind=kind,
        message=message,
    )
    session.add(row)
    session.commit()
    return row


def add_message(session: Session, case, author_role: str, content: str, author_user_id: str = "") -> Message:
    row = Message(
        id=new_id("msg"),
        case_id=case.id,
        author_role=author_role,
        author_user_id=author_user_id,
        content=content,
    )
    case.updated_at = utcnow()
    session.add(row)
    session.add(case)
    session.commit()
    return row
