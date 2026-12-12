from __future__ import annotations

import json
import time
from dataclasses import dataclass

from sqlmodel import Session, select

from app.agent.intake import (
    active_facts,
    fallback_classification,
    merge_facts,
    record_assumptions,
    stop_intake,
    validate_classification,
)
from app.agent.prompts import build_messages
from app.agent.questions import select_slot
from app.agent.signals import analyze
from app.agent.state import transition
from app.agent.tools.registry import execute
from app.audit import record
from app.config import get_settings
from app.ids import new_id
from app.knowledge import retrieve
from app.llm import get_llm, parse_json
from app.models import (
    Approval,
    AuditEvent,
    Case,
    CaseFact,
    Classification,
    Conflict,
    Decision,
    Message,
    Patch,
    Prd,
    PrRecord,
    User,
)
from app.notify import add_message, add_notification
from app.timeutil import utcnow

OPPOSITES = {
    "gross_separate": ("net collection", "subtracted inline", "no separate"),
    "net_inline": ("gross collection", "separate column"),
}
ASKING = {"gathering", "reopened", "classified"}


@dataclass
class Ctx:
    session: Session
    case: Case
    user: User
    tools_ok: list[str]


def handle_user_message(session: Session, case_id: str, text: str, user: User) -> dict:
    case = session.get(Case, case_id)
    if case is None:
        raise ValueError("case not found")
    message = add_message(session, case, "user", text, user.id)
    settings = get_settings()
    user_texts = _user_texts(session, case.id)
    signals = analyze(
        "\n".join(user_texts),
        [item for item in _signal_corpus(session) if item.get("id") != case.id],
    )
    case.last_signals_json = json.dumps(signals)
    session.add(case)
    session.commit()
    record(session, case_id=case.id, kind="signals", tool_name="analyze", input_obj={"text": text}, output_obj=signals)
    retrieved = retrieve(session, "\n".join(user_texts))
    record(
        session,
        case_id=case.id,
        kind="knowledge_retrieve",
        tool_name="retrieve",
        input_obj={"query": text},
        output_obj=retrieved,
    )
    observation = _observation(session, case, user_texts, text, message.id, signals, retrieved)
    extracted = _llm_json(session, case, "extract_facts", observation)
    facts_in = extracted.get("facts") if isinstance(extracted, dict) else []
    contradicted = merge_facts(session, case.id, facts_in if isinstance(facts_in, list) else [], message.id)
    _save_classification(session, case, _classify(session, case, user_texts, text, message.id))
    if contradicted:
        facts = active_facts(session, case.id)
        old = facts.get(contradicted[0], {}).get("value", "")
        new_rows = session.exec(
            select(CaseFact).where(CaseFact.case_id == case.id, CaseFact.key == contradicted[0], CaseFact.status == "contradicted")
        ).all()
        new_value = new_rows[-1].value if new_rows else ""
        if case.status in ASKING:
            _ask(session, case, user, slot=contradicted[0], challenge={"slot": contradicted[0], "old": old, "new": new_value})
            return {"paused": True}
    conflict = _locked_conflict(session, case, text, user)
    if conflict:
        return {"paused": True}
    clf = _latest(session, case.id)
    facts = active_facts(session, case.id)
    if case.status in ASKING and clf is not None:
        if not stop_intake(clf.confidence, clf.type, facts, case.questions_asked, settings.max_questions, settings.classify_stop):
            scores = json.loads(clf.alternatives_json or "{}") or signals["priors"]
            asked = json.loads(case.asked_slots_json or "[]")
            suggested = select_slot(scores, facts, asked)
            if suggested and case.questions_asked < settings.max_questions:
                if settings.llm_mode == "live":
                    _ask_live(session, case, suggested, scores, facts, asked)
                else:
                    _ask(session, case, user, slot=suggested, challenge=None)
                return {"paused": True}
        record_assumptions(session, case, clf.type, facts)
        if case.status == "gathering":
            transition(case, "classified")
            session.add(case)
            session.commit()
            record(session, case_id=case.id, kind="transition", tool_name="classified", output_obj={"to": "classified"})
    elif case.status == "gathering" and clf is not None:
        record_assumptions(session, case, clf.type, facts)
        transition(case, "classified")
        session.add(case)
        session.commit()
    _tool_loop(session, case, user)
    return {"paused": False}


def _ask_live(session, case, suggested: str, scores: dict, facts: dict, asked: list[str]) -> None:
    from app.agent.questions import PRIORITY, REQUIRED, filled

    candidates = []
    for slot in PRIORITY:
        if slot in asked or filled(facts, slot):
            continue
        if any(slot in REQUIRED.get(name, []) for name in scores):
            candidates.append(slot)
    if suggested not in candidates:
        candidates.insert(0, suggested)
    texts = _user_texts(session, case.id)
    observation = _observation(session, case, texts, texts[-1] if texts else "", "", None, None)
    observation["suggested_slot"] = suggested
    observation["candidate_slots"] = candidates
    observation["filled_slots"] = [key for key, fact in facts.items() if fact.get("value")]
    payload = _llm_json(session, case, "phrase_question", observation)
    chosen = str(payload.get("slot") or suggested)
    if chosen not in candidates:
        chosen = suggested
    question = str(payload.get("question") or "").strip()
    if not question:
        question = f"What should I record for {chosen}?"
    _store_question(session, case, chosen, question, facts)


def _ask(session, case, user, slot: str, challenge: dict | None) -> None:
    texts = _user_texts(session, case.id)
    observation = _observation(session, case, texts, texts[-1] if texts else "", "", None, None)
    observation["selected_slot"] = slot
    observation["challenge"] = challenge
    payload = _llm_json(session, case, "phrase_question", observation)
    question = str(payload.get("question") or "Could you add the missing detail?")
    _store_question(session, case, slot, question, active_facts(session, case.id))


def _store_question(session, case, slot: str, question: str, facts: dict) -> None:
    add_message(session, case, "assistant", question, "")
    asked = json.loads(case.asked_slots_json or "[]")
    if slot not in asked:
        asked.append(slot)
    case.asked_slots_json = json.dumps(asked)
    case.questions_asked += 1
    session.add(case)
    session.commit()
    redundant = bool(facts.get(slot) and facts[slot].get("status") != "contradicted" and facts[slot].get("value"))
    record(
        session,
        case_id=case.id,
        kind="question",
        tool_name="phrase_question",
        output_obj={"slot": slot, "redundant": redundant, "question": question},
    )


def _classify(session, case, user_texts, latest_text, message_id) -> dict:
    observation = _observation(session, case, user_texts, latest_text, message_id, None, None)
    payload = _llm_json(session, case, "classify", observation)
    try:
        return validate_classification(payload)
    except Exception:
        repaired = _llm_json(
            session,
            case,
            "classify",
            {**observation, "repair": "previous classification was invalid"},
        )
        try:
            return validate_classification(repaired)
        except Exception:
            return fallback_classification()


def _save_classification(session, case, data: dict, source: str = "model") -> Classification:
    current = session.exec(
        select(Classification).where(Classification.case_id == case.id, Classification.superseded_by == "")
    ).all()
    version = 1 + max((row.version for row in current), default=0)
    row = Classification(
        id=new_id("clf"),
        case_id=case.id,
        version=version,
        type=data["type"],
        confidence=data["confidence"],
        rationale=data["rationale"],
        evidence_refs_json=json.dumps(data["evidence_refs"]),
        alternatives_json=json.dumps(data["alternatives"]),
        would_change_if=data["would_change_if"],
        source=source,
    )
    session.add(row)
    session.commit()
    for previous in current:
        previous.superseded_by = row.id
        session.add(previous)
    session.commit()
    return row



def _required_next(observation: dict) -> str:
    patches = observation.get("patches") or []
    latest = patches[-1] if patches else None
    if latest and latest.get("status") == "proposed":
        return "run_tests"
    if (observation.get("failed_patches") or 0) >= 2:
        return "escalate"
    return ""


def _tool_loop(session, case, user) -> None:
    settings = get_settings()
    empty_parses = 0
    for _ in range(settings.max_steps_per_turn):
        session.refresh(case)
        if case.step_count >= settings.max_agent_steps:
            add_message(session, case, "assistant", "Step budget reached. I am stopping with the investigation so far.")
            return
        texts = _user_texts(session, case.id)
        observation = _observation(session, case, texts, texts[-1] if texts else "", "", None, None)
        required = _required_next(observation)
        observation["required_next"] = required
        payload = _llm_json(session, case, "tool_step", observation)
        if payload.get("_provider_error"):
            empty_parses += 1
            if empty_parses >= 2:
                add_message(session, case, "assistant", "The model provider returned an error. I am stopping this turn.")
                return
            continue
        tool = str(payload.get("tool") or "")
        args = payload.get("arguments") if isinstance(payload.get("arguments"), dict) else {}
        if isinstance(payload.get("arguments"), str):
            try:
                parsed_args = json.loads(payload["arguments"])
                args = parsed_args if isinstance(parsed_args, dict) else {}
            except json.JSONDecodeError:
                args = {}
        if required and tool and tool != required:
            record(
                session,
                case_id=case.id,
                kind="tool_call",
                actor=user.id,
                tool_name=tool,
                input_obj=args,
                output_obj={"ok": False, "output": f"required_next is {required}. Call that tool."},
            )
            case.step_count += 1
            session.add(case)
            session.commit()
            empty_parses += 1
            if empty_parses >= 2:
                add_message(session, case, "assistant", f"I need to call {required} before doing anything else.")
                return
            continue
        if not tool:
            empty_parses += 1
            record(
                session,
                case_id=case.id,
                kind="error",
                tool_name="tool_step",
                output_obj={"ok": False, "output": "model returned no tool"},
            )
            if empty_parses >= 2:
                add_message(session, case, "assistant", "I could not parse the model response. Please restate the request.")
                return
            continue
        empty_parses = 0
        tools_ok = list(observation.get("tools_completed") or [])
        if not tools_ok:
            tools_ok = [item["tool"] for item in observation["tool_trace"] if item.get("ok")]
        ctx = Ctx(session=session, case=case, user=user, tools_ok=tools_ok)
        started = time.perf_counter()
        result = execute(tool, args, ctx)
        tool_latency_ms = int((time.perf_counter() - started) * 1000)
        case.step_count += 1
        case.updated_at = utcnow()
        session.add(case)
        session.commit()
        record(
            session,
            case_id=case.id,
            kind="tool_call",
            actor=user.id,
            tool_name=tool,
            input_obj=args,
            output_obj={"ok": result.ok, "output": result.output[:4000]},
            latency_ms=tool_latency_ms,
        )
        if tool in {"reproduce_issue", "read_code", "read_logs", "read_config", "search_knowledge", "query_sandbox_db", "run_tests"}:
            texts = _user_texts(session, case.id)
            _save_classification(session, case, _classify(session, case, texts, texts[-1] if texts else "", ""))
        if result.user_message:
            add_message(session, case, "assistant", result.user_message)
        if result.pause or result.terminal:
            return
    add_message(session, case, "assistant", "Step budget reached. I am stopping with the investigation so far.")


def _llm_json(session, case, purpose: str, observation: dict) -> dict:
    from app.faults import bind_case, reset_case
    from app.llm import EvalBudgetExceeded, scrub

    messages = build_messages(purpose, observation)
    token = bind_case(case.id)
    try:
        try:
            result = get_llm().complete(purpose=purpose, messages=messages, observation=observation)
        except EvalBudgetExceeded:
            raise
        except Exception as exc:
            record(
                session,
                case_id=case.id,
                kind="error",
                tool_name=purpose,
                output_obj={"ok": False, "output": scrub(str(exc))[:500]},
            )
            return {"_provider_error": True}
        record(
            session,
            case_id=case.id,
            kind="llm_call",
            tool_name=purpose,
            input_obj={"messages": messages, "cost_basis": "projected_llama-3.3-70b-versatile"},
            output_obj={"text": result.text, "provider": result.provider, "model": result.model, "fallback_reason": result.fallback_reason},
            tokens_in=result.tokens_in,
            tokens_out=result.tokens_out,
            latency_ms=result.latency_ms,
        )
        try:
            data = parse_json(result.text)
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    finally:
        reset_case(token)


def _locked_conflict(session, case, text: str, user: User) -> bool:
    lowered = text.lower()
    decisions = session.exec(select(Decision).where(Decision.case_id == case.id, Decision.locked == True)).all()  # noqa: E712
    if not decisions:
        return False
    pre_signal = [
        decision.key
        for decision in decisions
        if any(phrase in lowered for phrase in OPPOSITES.get(decision.value, ()))
    ]
    payload = _llm_json(
        session,
        case,
        "check_contradiction",
        {
            "latest_user_text": text,
            "summary": (case.summary or "")[:1500],
            "phrase_pre_signal": pre_signal,
            "locked_decisions": [
                {"key": decision.key, "value": decision.value, "statement": decision.statement}
                for decision in decisions
            ],
        },
    )
    if not payload.get("contradicts"):
        return False
    key = str(payload.get("decision_key") or (pre_signal[0] if pre_signal else decisions[0].key))
    decision = next((item for item in decisions if item.key == key), decisions[0])
    approver = session.get(User, decision.approver)
    stakeholder_a = approver.name if approver else decision.approver or "approver"
    position_b = str(payload.get("position_b") or text)
    row = Conflict(
        id=new_id("conf"),
        case_id=case.id,
        topic=decision.key,
        decision_id=decision.id,
        position_a=decision.statement,
        stakeholder_a=stakeholder_a,
        position_b=position_b,
        stakeholder_b=user.name,
    )
    session.add(row)
    session.commit()
    message = (
        f"Conflict on {decision.key}. "
        f"{stakeholder_a} previously locked: {decision.statement}. "
        f"{user.name} now says: {position_b}. "
        "Both versions are kept. I did not change the PRD. A PM needs to resolve this."
    )
    add_message(session, case, "assistant", message)
    add_notification(session, role="pm", case_id=case.id, kind="follow_up", message=message)
    record(
        session,
        case_id=case.id,
        kind="tool_call",
        tool_name="record_conflict",
        output_obj={"ok": True, "output": message, "pre_signal": pre_signal, "rationale": payload.get("rationale", "")},
    )
    return True


def _observation(session, case, user_texts, latest_text, message_id, signals, retrieved) -> dict:
    if signals is None:
        signals = json.loads(case.last_signals_json or "{}")
    if retrieved is None:
        retrieved = retrieve(session, "\n".join(user_texts))
    clf = _latest(session, case.id)
    classification = None
    if clf is not None:
        classification = {
            "type": clf.type,
            "confidence": clf.confidence,
            "rationale": clf.rationale,
            "version": clf.version,
            "alternatives": json.loads(clf.alternatives_json or "{}"),
            "would_change_if": clf.would_change_if,
            "evidence_refs": json.loads(clf.evidence_refs_json or "[]"),
        }
    audits = session.exec(
        select(AuditEvent)
        .where(AuditEvent.case_id == case.id, AuditEvent.kind == "tool_call")
        .order_by(AuditEvent.created_at)
    ).all()
    full = []
    for audit in audits:
        try:
            payload = json.loads(audit.output_json or "{}")
        except json.JSONDecodeError:
            payload = {"ok": False, "output": audit.output_json}
        full.append(
            {
                "tool": audit.tool_name,
                "ok": bool(payload.get("ok")),
                "output": str(payload.get("output") or ""),
            }
        )
    trace = []
    for audit in audits[-8:]:
        try:
            payload = json.loads(audit.output_json or "{}")
        except json.JSONDecodeError:
            payload = {"ok": False, "output": audit.output_json}
        trace.append(
            {
                "tool": audit.tool_name,
                "ok": bool(payload.get("ok")),
                "output": str(payload.get("output") or "")[:1500],
            }
        )
    prds = session.exec(select(Prd).where(Prd.case_id == case.id)).all()
    patches = session.exec(select(Patch).where(Patch.case_id == case.id)).all()
    prs = session.exec(select(PrRecord).where(PrRecord.case_id == case.id)).all()
    conflicts = session.exec(select(Conflict).where(Conflict.case_id == case.id)).all()
    approvals = session.exec(select(Approval).where(Approval.case_id == case.id, Approval.status == "pending")).all()
    return {
        "case_id": case.id,
        "case_status": case.status,
        "facts": active_facts(session, case.id),
        "classification": classification,
        "signals": signals,
        "retrieval": retrieved,
        "corrections": retrieved.get("corrections", []),
        "tool_trace": trace,
        "tools_completed": [item["tool"] for item in full if item.get("ok")],
        "conflicts": [{"id": row.id, "status": row.status, "topic": row.topic} for row in conflicts],
        "pending_approvals": [{"id": row.id, "kind": row.kind} for row in approvals],
        "failed_patches": len([row for row in patches if row.status == "tests_failed"]),
        "questions_asked": case.questions_asked,
        "user_texts": user_texts,
        "latest_user_text": latest_text,
        "latest_message_id": message_id,
        "assumptions": json.loads(case.assumptions_json or "[]"),
        "prds": [{"id": row.id, "status": row.status, "title": row.title} for row in prds],
        "patches": [{"id": row.id, "test_passed": row.test_passed, "status": row.status, "attempt": row.attempt} for row in patches],
        "pr_records": [{"id": row.id, "patch_id": row.patch_id, "status": row.status} for row in prs],
    }


def _latest(session, case_id: str) -> Classification | None:
    rows = session.exec(
        select(Classification).where(Classification.case_id == case_id, Classification.superseded_by == "")
    ).all()
    if not rows:
        return None
    return max(rows, key=lambda row: row.version)


def _user_texts(session, case_id: str) -> list[str]:
    rows = session.exec(
        select(Message).where(Message.case_id == case_id, Message.author_role == "user").order_by(Message.created_at)
    ).all()
    return [row.content for row in rows]


def _signal_corpus(session) -> list[dict]:
    from app.models import KnowledgeItem

    rows = session.exec(select(KnowledgeItem).where(KnowledgeItem.superseded_by == "")).all()
    corpus = [{"id": row.id, "title": row.title, "body": row.body, "kind": row.kind} for row in rows if row.kind != "correction"]
    cases = session.exec(select(Case)).all()
    corpus.extend({"id": case.id, "title": case.title, "body": case.summary, "kind": "case"} for case in cases)
    return corpus


def rebuild_summary(session, case: Case) -> None:
    clf = _latest(session, case.id)
    facts = active_facts(session, case.id)
    lines = [f"Status: {case.status}"]
    if clf:
        lines.append(f"Classification: {clf.type} ({clf.confidence})")
    for key, fact in facts.items():
        lines.append(f"{key}: {fact['value']} [{fact['status']}]")
    case.summary = "\n".join(lines)[:4000]
    session.add(case)
    session.commit()
