from app.models import Case
from app.timeutil import utcnow

LEGAL = {
    "gathering": {"classified", "escalated"},
    "classified": {"investigating", "drafting_prd", "resolved", "escalated", "gathering"},
    "investigating": {"awaiting_approval", "escalated", "classified", "resolved"},
    "drafting_prd": {"awaiting_approval", "escalated", "classified"},
    "awaiting_approval": {"in_progress", "investigating", "drafting_prd", "resolved", "escalated"},
    "in_progress": {"resolved", "reopened", "escalated"},
    "resolved": {"reopened"},
    "escalated": {"reopened", "investigating"},
    "reopened": {"investigating", "drafting_prd", "gathering", "classified"},
}


def transition(case: Case, to_status: str) -> None:
    allowed = LEGAL.get(case.status, set())
    if to_status not in allowed:
        raise ValueError(f"illegal transition {case.status} -> {to_status}")
    case.status = to_status
    case.updated_at = utcnow()
