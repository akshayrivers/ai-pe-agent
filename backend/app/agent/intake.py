from __future__ import annotations

import json

from sqlmodel import Session, select

from app.agent.questions import REQUIRED, required_filled
from app.agent.signals import tokenize
from app.ids import new_id
from app.models import Case, CaseFact
from app.timeutil import utcnow

TYPES = ["bug", "feature", "enhancement", "config_ops", "duplicate"]


def active_facts(session: Session, case_id: str) -> dict[str, dict]:
    rows = session.exec(select(CaseFact).where(CaseFact.case_id == case_id)).all()
    current: dict[str, CaseFact] = {}
    for row in rows:
        if row.status == "contradicted":
            continue
        previous = current.get(row.key)
        if previous is None or row.updated_at >= previous.updated_at:
            current[row.key] = row
    return {
        key: {"value": row.value, "status": row.status, "confidence": row.confidence, "source": row.source}
        for key, row in current.items()
    }


def merge_facts(session: Session, case_id: str, extracted: list[dict], source: str) -> list[str]:
    contradicted: list[str] = []
    for item in extracted:
        key = str(item.get("key") or "").strip()
        value = str(item.get("value") or "").strip()
        if not key or not value:
            continue
        status = item.get("status") if item.get("status") in {"confirmed", "assumed"} else "confirmed"
        confidence = float(item.get("confidence") or 0.6)
        rows = session.exec(select(CaseFact).where(CaseFact.case_id == case_id, CaseFact.key == key)).all()
        confirmed = [row for row in rows if row.status == "confirmed"]
        if confirmed and confirmed[-1].value.strip().lower() != value.lower():
            old_tokens = set(tokenize(confirmed[-1].value))
            new_tokens = set(tokenize(value))
            if len(old_tokens & new_tokens) >= 4:
                confirmed[-1].value = value
                confirmed[-1].confidence = confidence
                confirmed[-1].source = source
                confirmed[-1].updated_at = utcnow()
                session.add(confirmed[-1])
                continue
            session.add(
                CaseFact(
                    id=new_id("fact"),
                    case_id=case_id,
                    key=key,
                    value=value,
                    source=source,
                    confidence=confidence,
                    status="contradicted",
                )
            )
            contradicted.append(key)
            continue
        current = [row for row in rows if row.status != "contradicted"]
        if current:
            row = current[-1]
            row.value = value
            row.status = status
            row.confidence = confidence
            row.source = source
            row.updated_at = utcnow()
            session.add(row)
        else:
            session.add(
                CaseFact(
                    id=new_id("fact"),
                    case_id=case_id,
                    key=key,
                    value=value,
                    source=source,
                    confidence=confidence,
                    status=status,
                )
            )
    session.commit()
    return contradicted


def stop_intake(confidence: float, type_: str, facts: dict, questions_asked: int, limit: int, threshold: float) -> bool:
    if questions_asked >= limit:
        return True
    if confidence >= threshold and required_filled(type_, facts):
        return True
    return False


def record_assumptions(session: Session, case: Case, type_: str, facts: dict) -> list[str]:
    missing = [slot for slot in REQUIRED.get(type_, []) if slot not in facts or not str(facts[slot].get("value", "")).strip()]
    for slot in missing:
        if facts.get(slot, {}).get("status") == "contradicted":
            continue
        if slot in facts and facts[slot].get("status") != "contradicted":
            continue
        session.add(
            CaseFact(
                id=new_id("fact"),
                case_id=case.id,
                key=slot,
                value="unspecified",
                source="stop_rule",
                confidence=0.2,
                status="assumed",
            )
        )
    case.assumptions_json = json.dumps(missing)
    session.add(case)
    session.commit()
    return missing


def validate_classification(data: dict) -> dict:
    if data.get("type") not in TYPES:
        raise ValueError("type")
    confidence = float(data.get("confidence"))
    if not 0 <= confidence <= 1:
        raise ValueError("confidence")
    if not str(data.get("would_change_if") or "").strip():
        raise ValueError("would_change_if")
    alternatives = data.get("alternatives") or {}
    if any(name not in alternatives for name in TYPES):
        raise ValueError("alternatives")
    return {
        "type": data["type"],
        "confidence": confidence,
        "rationale": str(data.get("rationale") or ""),
        "evidence_refs": list(data.get("evidence_refs") or []),
        "alternatives": {name: float(alternatives[name]) for name in TYPES},
        "would_change_if": str(data["would_change_if"]),
    }


def fallback_classification() -> dict:
    return {
        "type": "bug",
        "confidence": 0.3,
        "rationale": "fallback after malformed classification",
        "evidence_refs": [],
        "alternatives": {name: 0.3 if name == "bug" else 0.05 for name in TYPES},
        "would_change_if": "a well-formed classification is produced",
    }
