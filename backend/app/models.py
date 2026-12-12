from __future__ import annotations

from datetime import datetime

from sqlmodel import Field, SQLModel

from app.timeutil import utcnow


class User(SQLModel, table=True):
    __tablename__ = "users"
    id: str = Field(primary_key=True)
    name: str
    email: str
    role: str
    token: str = Field(index=True, unique=True)


class Case(SQLModel, table=True):
    __tablename__ = "cases"
    id: str = Field(primary_key=True)
    title: str
    status: str = "gathering"
    requester_id: str = Field(index=True)
    summary: str = ""
    step_count: int = 0
    questions_asked: int = 0
    asked_slots_json: str = "[]"
    last_signals_json: str = "{}"
    assumptions_json: str = "[]"
    resolution: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Message(SQLModel, table=True):
    __tablename__ = "messages"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    author_role: str
    author_user_id: str = ""
    content: str
    created_at: datetime = Field(default_factory=utcnow)


class CaseFact(SQLModel, table=True):
    __tablename__ = "case_facts"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    key: str
    value: str
    source: str = ""
    confidence: float = 0.0
    status: str = "confirmed"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Classification(SQLModel, table=True):
    __tablename__ = "classifications"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    version: int
    type: str
    confidence: float
    rationale: str
    evidence_refs_json: str = "[]"
    alternatives_json: str = "{}"
    would_change_if: str = ""
    source: str = "model"
    superseded_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Ticket(SQLModel, table=True):
    __tablename__ = "tickets"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    title: str
    description: str = ""
    acceptance_criteria: str
    status: str = "open"
    assignee_role: str = "engineer"
    blocker: str = ""
    depends_on: str = ""
    validation_check: str = "manual"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Prd(SQLModel, table=True):
    __tablename__ = "prds"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    title: str
    current_version: int = 1
    status: str = "draft"
    created_at: datetime = Field(default_factory=utcnow)


class PrdVersion(SQLModel, table=True):
    __tablename__ = "prd_versions"
    id: str = Field(primary_key=True)
    prd_id: str = Field(index=True)
    version: int
    content_json: str
    created_at: datetime = Field(default_factory=utcnow)


class Decision(SQLModel, table=True):
    __tablename__ = "decisions"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    prd_id: str = Field(index=True)
    key: str
    statement: str
    value: str
    tag: str
    locked: bool = False
    approver: str = ""
    approved_at: datetime | None = None
    introduced_in_version: int = 1
    created_at: datetime = Field(default_factory=utcnow)


class Conflict(SQLModel, table=True):
    __tablename__ = "conflicts"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    topic: str
    decision_id: str = ""
    position_a: str
    stakeholder_a: str
    position_b: str
    stakeholder_b: str
    status: str = "open"
    resolution: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Approval(SQLModel, table=True):
    __tablename__ = "approvals"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    kind: str
    target_id: str
    status: str = "pending"
    required_role: str
    summary: str = ""
    requested_by: str = ""
    decided_by: str = ""
    comment: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    decided_at: datetime | None = None


class Patch(SQLModel, table=True):
    __tablename__ = "patches"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    attempt: int
    hypothesis: str
    relative_path: str
    function_name: str = ""
    old_snippet: str = ""
    new_snippet: str = ""
    diff_text: str = ""
    test_output: str = ""
    test_passed: bool = False
    status: str = "proposed"
    created_at: datetime = Field(default_factory=utcnow)


class PrRecord(SQLModel, table=True):
    __tablename__ = "pr_records"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    patch_id: str
    summary: str
    diff_text: str = ""
    test_output: str = ""
    test_passed: bool = False
    status: str = "open"
    created_at: datetime = Field(default_factory=utcnow)


class KnowledgeItem(SQLModel, table=True):
    __tablename__ = "knowledge_items"
    id: str = Field(primary_key=True)
    kind: str
    title: str
    body: str = ""
    pattern: str = ""
    wrong_decision: str = ""
    right_decision: str = ""
    reason: str = ""
    version: int = 1
    effective_date: str = "2024-01-01"
    owner: str = ""
    authority_rank: int = 10
    contradicts_id: str = ""
    source_case_id: str = ""
    superseded_by: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Feedback(SQLModel, table=True):
    __tablename__ = "feedback"
    id: str = Field(primary_key=True)
    case_id: str = Field(index=True)
    user_id: str
    rating: int
    comment: str = ""
    correction: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Notification(SQLModel, table=True):
    __tablename__ = "notifications"
    id: str = Field(primary_key=True)
    role: str = Field(index=True)
    user_id: str = ""
    case_id: str = ""
    kind: str
    message: str
    read: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class AuditEvent(SQLModel, table=True):
    __tablename__ = "audit_events"
    id: str = Field(primary_key=True)
    case_id: str = Field(default="", index=True)
    kind: str
    actor: str = "agent"
    tool_name: str = ""
    input_json: str = "{}"
    output_json: str = "{}"
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0
    created_at: datetime = Field(default_factory=utcnow)


class FaultControl(SQLModel, table=True):
    __tablename__ = "fault_controls"
    id: str = Field(primary_key=True)
    mode: str = "off"
    tool_name: str = ""
    remaining: int = 0
    updated_at: datetime = Field(default_factory=utcnow)
