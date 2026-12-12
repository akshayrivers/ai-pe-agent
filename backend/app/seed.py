from __future__ import annotations

from sqlmodel import Session, select

from app.models import KnowledgeItem, User
from app.timeutil import utcnow

USERS = [
    ("u_req", "Riya Sen", "riya@northline.example", "requester", "requester-token"),
    ("u_pm", "Arun Mehta", "arun@northline.example", "pm", "pm-token"),
    ("u_eng", "Dev Shah", "dev@northline.example", "engineer", "engineer-token"),
    ("u_admin", "Noor Khan", "noor@northline.example", "admin", "admin-token"),
]

KNOWLEDGE = [
    {
        "id": "kb_trai_window",
        "kind": "business_rule",
        "title": "Outbound calling window",
        "owner": "compliance",
        "authority_rank": 40,
        "effective_date": "2024-01-01",
        "body": (
            "TRAI regulations and company compliance policy prohibit outbound collection "
            "calls before 09:00 and after 19:00 Asia/Kolkata. The dialer must block calls "
            "outside this calling window. This is intentional and is not a software defect. "
            "Changing the window is a policy exception and requires compliance admin approval. "
            "The phrases 7 PM and 19:00 refer to the same stop."
        ),
    },
    {
        "id": "kb_dash_def",
        "kind": "doc",
        "title": "Collection dashboard total",
        "owner": "product",
        "authority_rank": 20,
        "effective_date": "2025-01-15",
        "body": (
            "The collected total sums non-reversed payment and partial_payment transaction "
            "amounts once. Allocation rows split a payment across loans and are not additional "
            "money. Reversed transactions are excluded from the total and shown separately."
        ),
    },
    {
        "id": "kb_dash_2024",
        "kind": "resolved_bug",
        "title": "2024-11 partial payments double counted",
        "owner": "engineering",
        "authority_rank": 10,
        "effective_date": "2024-11-02",
        "body": (
            "Root cause: collection_total added payment_allocations.amount on top of "
            "transactions.amount and included reversed rows. The fix is to sum non-reversed "
            "transaction amounts only. A dashboard total higher than the raw sum means this "
            "defect is back. Do not call a new report a duplicate of this closed bug without "
            "checking the current code."
        ),
    },
    {
        "id": "kb_productivity",
        "kind": "doc",
        "title": "Agent productivity baseline",
        "owner": "ops",
        "authority_rank": 20,
        "effective_date": "2025-09-01",
        "body": (
            "Ops measures collection agent productivity with promise-to-pay counts, after-call "
            "wrap-up seconds, and idle seconds on agent_sessions. The in-call assist panel does "
            "not reduce wrap-up. More dials are not the productivity metric."
        ),
    },
    {
        "id": "kb_assist",
        "kind": "prd",
        "title": "In-call agent assist",
        "owner": "product",
        "authority_rank": 10,
        "effective_date": "2025-04-01",
        "body": (
            "Shipped panel that suggests a script during a live call. Out of scope: wrap-up, "
            "disposition, and after-call work."
        ),
    },
    {
        "id": "kb_ops_csv",
        "kind": "doc",
        "title": "Ops export layout",
        "owner": "ops",
        "authority_rank": 20,
        "effective_date": "2025-06-01",
        "contradicts_id": "kb_fin_csv",
        "body": (
            "CSV export layout for collections. Show gross collections only and reversals in a "
            "separate column."
        ),
    },
    {
        "id": "kb_fin_csv",
        "kind": "doc",
        "title": "Finance export layout",
        "owner": "finance",
        "authority_rank": 20,
        "effective_date": "2025-06-01",
        "contradicts_id": "kb_ops_csv",
        "body": (
            "CSV export layout for collections. Show net collections with reversals subtracted "
            "inline and no separate reversals column."
        ),
    },
]


def seed_if_empty(session: Session) -> None:
    if session.get(User, "u_req") is None:
        for uid, name, email, role, token in USERS:
            session.add(User(id=uid, name=name, email=email, role=role, token=token))
    if session.exec(select(KnowledgeItem).where(KnowledgeItem.id == "kb_trai_window")).first() is None:
        now = utcnow()
        for row in KNOWLEDGE:
            session.add(KnowledgeItem(created_at=now, updated_at=now, **row))
    session.commit()
