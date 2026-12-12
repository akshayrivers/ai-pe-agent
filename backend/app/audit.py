from __future__ import annotations

import json

from sqlmodel import Session

from app.ids import new_id
from app.models import AuditEvent

INPUT_USD_PER_MILLION = 0.59
OUTPUT_USD_PER_MILLION = 0.79


def project_cost(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * INPUT_USD_PER_MILLION + tokens_out * OUTPUT_USD_PER_MILLION) / 1_000_000


def record(
    session: Session,
    *,
    case_id: str = "",
    kind: str,
    actor: str = "agent",
    tool_name: str = "",
    input_obj=None,
    output_obj=None,
    tokens_in: int = 0,
    tokens_out: int = 0,
    latency_ms: int = 0,
    cost_usd: float | None = None,
) -> AuditEvent:
    if cost_usd is None:
        cost_usd = project_cost(tokens_in, tokens_out) if (tokens_in or tokens_out) else 0.0
    row = AuditEvent(
        id=new_id("aud"),
        case_id=case_id or "",
        kind=kind,
        actor=actor,
        tool_name=tool_name,
        input_json=json.dumps(input_obj, default=str) if not isinstance(input_obj, str) else input_obj,
        output_json=json.dumps(output_obj, default=str) if not isinstance(output_obj, str) else output_obj,
        tokens_in=tokens_in,
        tokens_out=tokens_out,
        latency_ms=latency_ms,
        cost_usd=cost_usd,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row
