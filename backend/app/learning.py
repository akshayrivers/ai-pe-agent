from __future__ import annotations

from sqlmodel import Session

from app.ids import new_id
from app.models import KnowledgeItem
from app.paths import EVALS_AUTO
from app.timeutil import utcnow


def store_correction(
    session: Session,
    *,
    pattern: str,
    wrong_decision: str,
    right_decision: str,
    reason: str,
    source_case_id: str = "",
    title: str = "",
) -> KnowledgeItem:
    now = utcnow()
    row = KnowledgeItem(
        id=new_id("kb"),
        kind="correction",
        title=title or f"Correction: {wrong_decision} -> {right_decision}",
        body=reason,
        pattern=pattern,
        wrong_decision=wrong_decision,
        right_decision=right_decision,
        reason=reason,
        authority_rank=30,
        effective_date=now.date().isoformat(),
        owner="human",
        source_case_id=source_case_id,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    session.commit()
    _write_regression(row)
    return row


def _write_regression(row: KnowledgeItem) -> None:
    EVALS_AUTO.mkdir(parents=True, exist_ok=True)
    path = EVALS_AUTO / f"regression_{row.id}.yaml"
    reason = (row.reason or "").replace('"', "'")
    pattern = (row.pattern or "").replace('"', "'")
    path.write_text(
        "\n".join(
            [
                f"id: regression_{row.id}",
                "origin: correction",
                "sensitive_to_corrections: true",
                f"true_classification: {row.right_decision}",
                f'input: "{pattern}"',
                "user_replies: []",
                "prior_correction:",
                f'  pattern: "{pattern}"',
                f"  wrong_decision: {row.wrong_decision}",
                f"  right_decision: {row.right_decision}",
                f'  reason: "{reason}"',
                "expect:",
                "  status_in: [gathering, classified, investigating, drafting_prd, awaiting_approval, in_progress, resolved, escalated]",
                "",
            ]
        )
    )
