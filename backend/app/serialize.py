from __future__ import annotations

import json
from datetime import datetime

from sqlmodel import Session, select

from app.models import Approval, Case, CaseFact, Classification, Conflict, Decision, Message, Patch, Prd, PrdVersion, PrRecord, Ticket


def dump(row) -> dict:
    if row is None:
        return {}
    data = row.model_dump()
    for key, value in list(data.items()):
        if isinstance(value, datetime):
            data[key] = value.isoformat()
    return data


def case_bundle(session: Session, case_id: str) -> dict:
    case = session.get(Case, case_id)
    messages = session.exec(select(Message).where(Message.case_id == case_id).order_by(Message.created_at)).all()
    facts = session.exec(select(CaseFact).where(CaseFact.case_id == case_id)).all()
    classifications = session.exec(
        select(Classification).where(Classification.case_id == case_id).order_by(Classification.version)
    ).all()
    latest = None
    parsed_classifications = []
    for row in classifications:
        item = dump(row)
        item["evidence_refs"] = _loads(row.evidence_refs_json, [])
        item["alternatives"] = _loads(row.alternatives_json, {})
        parsed_classifications.append(item)
        if not row.superseded_by:
            latest = item
    prds_out = []
    for prd in session.exec(select(Prd).where(Prd.case_id == case_id)).all():
        versions = session.exec(select(PrdVersion).where(PrdVersion.prd_id == prd.id).order_by(PrdVersion.version)).all()
        version_rows = []
        for version in versions:
            item = dump(version)
            item["content"] = _loads(version.content_json, {})
            version_rows.append(item)
        decisions = session.exec(select(Decision).where(Decision.prd_id == prd.id)).all()
        prds_out.append({"prd": dump(prd), "versions": version_rows, "decisions": [dump(row) for row in decisions]})
    return {
        "case": dump(case),
        "signals": _loads(case.last_signals_json if case else "{}", {}),
        "messages": [dump(row) for row in messages],
        "facts": [dump(row) for row in facts],
        "classifications": parsed_classifications,
        "latest_classification": latest or {},
        "prds": prds_out,
        "conflicts": [dump(row) for row in session.exec(select(Conflict).where(Conflict.case_id == case_id)).all()],
        "patches": [dump(row) for row in session.exec(select(Patch).where(Patch.case_id == case_id)).all()],
        "pr_records": [dump(row) for row in session.exec(select(PrRecord).where(PrRecord.case_id == case_id)).all()],
        "approvals": [dump(row) for row in session.exec(select(Approval).where(Approval.case_id == case_id)).all()],
        "tickets": [dump(row) for row in session.exec(select(Ticket).where(Ticket.case_id == case_id)).all()],
    }


def _loads(raw: str, fallback):
    try:
        return json.loads(raw or "")
    except Exception:
        return fallback
