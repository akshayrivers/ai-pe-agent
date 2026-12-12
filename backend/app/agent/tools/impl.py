from __future__ import annotations

import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml
from sqlmodel import select

from app.agent.patching import PatchApplyError, apply_patch
from app.agent.policy_rules import prereq_error
from app.agent.reproduce import business_date_check, calling_window_check, dashboard_check
from app.agent.state import transition
from app.ids import new_id
from app.knowledge import retrieve
from app.models import (
    Approval,
    Case,
    Classification,
    Conflict,
    Decision,
    Patch,
    Prd,
    PrdVersion,
    PrRecord,
    Ticket,
    User,
)
from app.notify import add_message, add_notification
from app.paths import SANDBOX_ROOT
from app.timeutil import utcnow

SPEC_MAP = {
    "dashboard.py": "tests/spec/test_dashboard_expected.py",
    "settlement.py": "tests/spec/test_business_date_expected.py",
    "dialer.py": "tests/spec/test_calling_window.py",
}
REQUIRED_ROLE = {"patch": "engineer", "prd": "pm", "rule_change": "admin"}
PRD_FIELDS = [
    "problem",
    "users",
    "baseline",
    "goals_metrics",
    "proposed_solution",
    "alternatives",
    "non_goals",
    "edge_cases",
    "open_questions",
    "dependencies",
    "acceptance_criteria",
]


def _view(ctx, args: dict) -> dict:
    session = ctx.session
    case = ctx.case
    clf = session.exec(
        select(Classification).where(Classification.case_id == case.id, Classification.superseded_by == "")
    ).first()
    tools = ctx.tools_ok
    patches = session.exec(select(Patch).where(Patch.case_id == case.id)).all()
    failed = len([row for row in patches if row.status == "tests_failed"])
    latest = patches[-1] if patches else None
    prd = session.exec(select(Prd).where(Prd.case_id == case.id)).all()
    prd_status = prd[-1].status if prd else ""
    open_conflict = session.exec(select(Conflict).where(Conflict.case_id == case.id, Conflict.status == "open")).first()
    locked_change = False
    if args.get("decisions"):
        existing = session.exec(select(Decision).where(Decision.case_id == case.id, Decision.locked == True)).all()  # noqa: E712
        by_key = {row.key: row for row in existing}
        for item in args["decisions"]:
            current = by_key.get(item.get("key"))
            if current and (item.get("value") != current.value or item.get("statement") != current.statement):
                locked_change = True
    assumption_locked = any(
        item.get("tag") == "assumption" and item.get("locked") for item in (args.get("decisions") or [])
    )
    return {
        "type": clf.type if clf else "",
        "tools_ok": tools,
        "failed_patches": failed,
        "has_patch": bool(patches) or bool(args.get("patch_id")),
        "latest_patch_passed": bool(latest and latest.test_passed),
        "latest_patch_status": latest.status if latest else "",
        "prd_status": prd_status,
        "open_conflict": bool(open_conflict),
        "locked_change": locked_change,
        "assumption_locked": assumption_locked,
    }


def _guard(ctx, name: str, args: dict):
    from app.agent.tools.registry import ToolResult

    error = prereq_error(name, args, _view(ctx, args))
    if error:
        return ToolResult(output=error, ok=False)
    return None


def _maybe_investigate(ctx) -> None:
    clf = ctx.session.exec(
        select(Classification).where(Classification.case_id == ctx.case.id, Classification.superseded_by == "")
    ).first()
    if ctx.case.status == "classified" and clf and clf.type in {"bug", "config_ops"}:
        transition(ctx.case, "investigating")
        ctx.session.add(ctx.case)
        ctx.session.commit()


def tool_ask_user(ctx, args):
    from app.agent.tools.registry import ToolResult

    question = str(args.get("question") or "What should I do next?")
    return ToolResult(output=question, user_message=question, pause=True)


def tool_search_knowledge(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "search_knowledge", args)
    if blocked:
        return blocked
    _maybe_investigate(ctx)
    result = retrieve(ctx.session, str(args.get("query") or ""))
    lines = []
    for hit in result["hits"]:
        lines.append(f"{hit['id']} [{hit['kind']}] {hit['title']} score={hit['score']}")
    for conflict in result["conflicts"]:
        lines.append(conflict["note"])
    for correction in result["corrections"]:
        lines.append(
            f"correction {correction['id']}: {correction['wrong_decision']} -> {correction['right_decision']}"
        )
    return ToolResult(output="\n".join(lines) or "no hits")


def tool_find_duplicates(ctx, args):
    from app.agent.tools.registry import ToolResult

    result = retrieve(ctx.session, str(args.get("query") or ""))
    lines = [f"{hit['id']} score={hit['score']} {hit['title']}" for hit in result["hits"]]
    return ToolResult(output="\n".join(lines) or "no duplicates")


def tool_query_sandbox_db(ctx, args):
    from app.agent.tools.registry import ToolResult

    _maybe_investigate(ctx)
    sql = _guard_sql(str(args.get("sql") or ""))
    path = SANDBOX_ROOT / "data" / "collections.db"
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(sql).fetchall()
    finally:
        conn.close()
    if not rows:
        return ToolResult(output="no rows")
    lines = [", ".join(f"{key}={row[key]}" for key in row.keys()) for row in rows]
    return ToolResult(output="\n".join(lines))


def _guard_sql(sql: str) -> str:
    statement = sql.strip().rstrip(";")
    if ";" in statement:
        raise ValueError("single statement only")
    if not re.match(r"(?is)^(select|with)\b", statement):
        raise ValueError("read-only")
    if re.search(r"(?is)\b(insert|update|delete|drop|alter|attach|pragma|replace)\b", statement):
        raise ValueError("read-only")
    if not re.search(r"(?is)\blimit\b", statement):
        statement += " LIMIT 50"
    return statement


def tool_read_logs(ctx, args):
    from app.agent.tools.registry import ToolResult

    _maybe_investigate(ctx)
    pattern = str(args.get("pattern") or "")
    limit = min(int(args.get("limit") or 30), 40)
    lines = (SANDBOX_ROOT / "logs" / "app.log").read_text().splitlines()
    if pattern:
        lines = [line for line in lines if pattern.lower() in line.lower()]
    return ToolResult(output="\n".join(lines[:limit]) or "no log lines")


def tool_read_code(ctx, args):
    from app.agent.tools.registry import ToolResult

    _maybe_investigate(ctx)
    relative = str(args.get("path") or "")
    path = _safe_sandbox_path(relative)
    lines = path.read_text().splitlines()[:100]
    numbered = "\n".join(f"{index + 1:4d}|{line}" for index, line in enumerate(lines))
    return ToolResult(output=numbered)


def tool_read_config(ctx, args):
    from app.agent.tools.registry import ToolResult

    _maybe_investigate(ctx)
    config = yaml.safe_load((SANDBOX_ROOT / "config.yaml").read_text())
    return ToolResult(output=json.dumps(config))


def tool_reproduce_issue(ctx, args):
    from app.agent.tools.registry import ToolResult

    _maybe_investigate(ctx)
    check = args.get("check")
    if check == "dashboard_total":
        output = dashboard_check(str(args.get("as_of") or "2026-03-31"))
    elif check == "business_date":
        output = business_date_check()
    elif check == "calling_window":
        output = calling_window_check()
    else:
        return ToolResult(output="unknown check", ok=False)
    return ToolResult(output=output)


def tool_set_fact(ctx, args):
    from app.agent.intake import merge_facts
    from app.agent.tools.registry import ToolResult

    status = args.get("status") if args.get("status") in {"confirmed", "assumed"} else "confirmed"
    merge_facts(
        ctx.session,
        ctx.case.id,
        [{"key": args.get("key"), "value": args.get("value"), "confidence": 0.9 if status == "confirmed" else 0.4, "status": status}],
        source="tool",
    )
    return ToolResult(output=f"fact {args.get('key')} recorded")



def tool_propose_patch(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "propose_patch", args)
    if blocked:
        return blocked
    relative = str(args.get("relative_path") or "")
    path = _safe_sandbox_path(relative)
    original = path.read_text()
    function_name = str(args.get("function_name") or "").strip()
    new_function = str(args.get("new_function") or args.get("new_snippet") or "")
    new_source = str(args.get("new_source") or "")
    try:
        updated = apply_patch(original, function_name=function_name, new_function=new_function, new_source=new_source)
    except PatchApplyError as exc:
        return ToolResult(output=str(exc), ok=False)
    stored_name = function_name or "__file__"
    diff = "".join(
        difflib.unified_diff(
            original.splitlines(keepends=True),
            updated.splitlines(keepends=True),
            fromfile=f"a/{relative}",
            tofile=f"b/{relative}",
        )
    )
    previous = ctx.session.exec(select(Patch).where(Patch.case_id == ctx.case.id)).all()
    row = Patch(
        id=new_id("pat"),
        case_id=ctx.case.id,
        attempt=len(previous) + 1,
        hypothesis=str(args.get("hypothesis") or ""),
        relative_path=relative,
        function_name=stored_name,
        old_snippet=original if stored_name == "__file__" else "",
        new_snippet=updated if stored_name == "__file__" else (new_function or new_source),
        diff_text=diff,
        status="proposed",
    )
    ctx.session.add(row)
    ctx.session.commit()
    return ToolResult(output=f"patch_id={row.id}\nstatus=proposed\n{diff}")


def tool_run_tests(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "run_tests", args)
    if blocked:
        return blocked
    patch_id = args.get("patch_id")
    if patch_id:
        patch = ctx.session.get(Patch, patch_id)
    else:
        patches = ctx.session.exec(select(Patch).where(Patch.case_id == ctx.case.id)).all()
        patch = patches[-1] if patches else None
    if patch is None:
        return ToolResult(output="no patch", ok=False)
    spec = SPEC_MAP.get(Path(patch.relative_path).name)
    if spec is None:
        patch.status = "rejected"
        patch.test_passed = False
        patch.test_output = "no spec mapped for this file"
        ctx.session.add(patch)
        ctx.session.commit()
        return ToolResult(output="no spec mapped for this file", ok=False)
    tmp = Path(tempfile.mkdtemp(prefix="casework-"))
    try:
        dest = tmp / "sandbox"
        shutil.copytree(SANDBOX_ROOT, dest, ignore=shutil.ignore_patterns("__pycache__", "*.db", "*.pyc"))
        target = dest / patch.relative_path
        original = target.read_text()
        try:
            if patch.function_name == "__file__":
                updated = patch.new_snippet
            else:
                updated = apply_patch(original, function_name=patch.function_name, new_function=patch.new_snippet)
        except PatchApplyError as exc:
            return ToolResult(output=f"could not reapply patch: {exc}", ok=False)
        target.write_text(updated)
        (dest / "pytest.ini").write_text("[pytest]\naddopts =\n")
        env = os.environ.copy()
        env["PYTHONPATH"] = str(dest)
        env.pop("PYTEST_ADDOPTS", None)
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-c", str(dest / "pytest.ini"), spec],
            cwd=dest,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        passed = proc.returncode == 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    from app.faults import FORCED_PYTEST, force_test_failure_active

    if force_test_failure_active():
        from app.audit import record
        from app.notify import add_message

        passed = False
        output = (output or "") + FORCED_PYTEST
        message = "Injected fault: run_tests is reporting failure after the suite ran."
        record(
            ctx.session,
            case_id=ctx.case.id,
            kind="fault",
            actor="fault",
            tool_name="run_tests",
            input_obj={"mode": "force_test_failure"},
            output_obj={"message": message},
        )
        add_message(ctx.session, ctx.case, "system", message)
    patch.test_output = output[-8000:]
    patch.test_passed = passed
    patch.status = "tests_passed" if passed else "tests_failed"
    ctx.session.add(patch)
    ctx.session.commit()
    flag = "true" if passed else "false"
    return ToolResult(output=f"patch_id={patch.id}\ntest_passed={flag}\n{patch.test_output}")


def tool_create_pr_record(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "create_pr_record", args)
    if blocked:
        return blocked
    patch = ctx.session.get(Patch, args.get("patch_id")) if args.get("patch_id") else None
    if patch is None:
        patches = ctx.session.exec(select(Patch).where(Patch.case_id == ctx.case.id)).all()
        patch = patches[-1] if patches else None
    if patch is None or not patch.test_passed:
        return ToolResult(output="latest patch has not passed tests", ok=False)
    row = PrRecord(
        id=new_id("pr"),
        case_id=ctx.case.id,
        patch_id=patch.id,
        summary=str(args.get("summary") or patch.hypothesis),
        diff_text=patch.diff_text,
        test_output=patch.test_output,
        test_passed=True,
        status="open",
    )
    ctx.session.add(row)
    ctx.session.commit()
    return ToolResult(output=f"pr_id={row.id}\npatch_id={patch.id}\nstatus=open")


def tool_request_approval(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "request_approval", args)
    if blocked:
        return blocked
    kind = str(args.get("kind") or "")
    if kind not in REQUIRED_ROLE:
        return ToolResult(output="unknown approval kind", ok=False)
    if kind == "prd":
        prd = ctx.session.get(Prd, args.get("target_id"))
        if prd:
            prd.status = "pending_approval"
            ctx.session.add(prd)
    row = Approval(
        id=new_id("apr"),
        case_id=ctx.case.id,
        kind=kind,
        target_id=str(args.get("target_id") or ctx.case.id),
        required_role=REQUIRED_ROLE[kind],
        summary=str(args.get("summary") or ""),
        requested_by=ctx.user.id,
    )
    ctx.session.add(row)
    if ctx.case.status in {"investigating", "drafting_prd"}:
        transition(ctx.case, "awaiting_approval")
        ctx.session.add(ctx.case)
    ctx.session.commit()
    add_notification(
        ctx.session,
        role=row.required_role,
        case_id=ctx.case.id,
        kind="approval_needed",
        message=f"{kind} approval needed: {row.summary}",
    )
    return ToolResult(output=f"approval_id={row.id}\nkind={kind}\nrequired_role={row.required_role}")


def tool_escalate(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "escalate", args)
    if blocked:
        return blocked
    from app.models import AuditEvent, CaseFact

    facts = ctx.session.exec(select(CaseFact).where(CaseFact.case_id == ctx.case.id)).all()
    patches = ctx.session.exec(select(Patch).where(Patch.case_id == ctx.case.id)).all()
    lines = [
        f"reason: {args.get('reason') or ''}",
        f"summary: {args.get('investigation_summary') or ''}",
        "facts:",
    ]
    lines.extend(f"- {fact.key}={fact.value} [{fact.status}]" for fact in facts)
    lines.append("hypotheses:")
    for patch in patches:
        lines.append(f"- attempt {patch.attempt}: {patch.hypothesis} status={patch.status}")
        lines.append(patch.diff_text or "")
        lines.append(patch.test_output[-1500:] if patch.test_output else "")
    audits = ctx.session.exec(
        select(AuditEvent).where(AuditEvent.case_id == ctx.case.id, AuditEvent.tool_name == "reproduce_issue")
    ).all()
    for audit in audits:
        lines.append(audit.output_json)
    packet = "\n".join(lines)
    ctx.case.resolution = packet
    transition(ctx.case, "escalated")
    ctx.session.add(ctx.case)
    ctx.session.commit()
    return ToolResult(output=packet, user_message=packet, pause=True, terminal=True)


def tool_draft_prd(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "draft_prd", args)
    if blocked:
        return blocked
    clf = ctx.session.exec(
        select(Classification).where(Classification.case_id == ctx.case.id, Classification.superseded_by == "")
    ).first()
    if ctx.case.status == "classified" and clf and clf.type in {"feature", "enhancement"}:
        transition(ctx.case, "drafting_prd")
    content, reject = _prd_content(ctx, args.get("fields") or {})
    if reject:
        return ToolResult(output=reject, ok=False)
    decisions = _normalize_decisions(args.get("decisions") or [])
    content["decisions"] = decisions
    prd = Prd(id=new_id("prd"), case_id=ctx.case.id, title=str(args.get("title") or "Untitled PRD"), current_version=1)
    ctx.session.add(prd)
    ctx.session.add(PrdVersion(id=new_id("prdv"), prd_id=prd.id, version=1, content_json=json.dumps(content)))
    for item in decisions:
        ctx.session.add(
            Decision(
                id=new_id("dec"),
                case_id=ctx.case.id,
                prd_id=prd.id,
                key=item["key"],
                statement=item["statement"],
                value=item["value"],
                tag=item["tag"],
                locked=False,
                introduced_in_version=1,
            )
        )
    ctx.session.add(ctx.case)
    ctx.session.commit()
    return ToolResult(output=f"prd_id={prd.id}\nversion=1")


def tool_update_prd(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "update_prd", args)
    if blocked:
        return blocked
    prd = ctx.session.get(Prd, args.get("prd_id"))
    if prd is None:
        return ToolResult(output="prd not found", ok=False)
    version = prd.current_version + 1
    content, reject = _prd_content(ctx, args.get("fields") or {})
    if reject:
        return ToolResult(output=reject, ok=False)
    decisions = _normalize_decisions(args.get("decisions") or [])
    content["decisions"] = decisions
    prd.current_version = version
    ctx.session.add(prd)
    ctx.session.add(PrdVersion(id=new_id("prdv"), prd_id=prd.id, version=version, content_json=json.dumps(content)))
    ctx.session.commit()
    return ToolResult(output=f"prd_id={prd.id}\nversion={version}")


def tool_record_conflict(ctx, args):
    from app.agent.tools.registry import ToolResult

    row = Conflict(
        id=new_id("conf"),
        case_id=ctx.case.id,
        topic=str(args.get("topic") or ""),
        decision_id=str(args.get("decision_id") or ""),
        position_a=str(args.get("position_a") or ""),
        stakeholder_a=str(args.get("stakeholder_a") or ""),
        position_b=str(args.get("position_b") or ""),
        stakeholder_b=str(args.get("stakeholder_b") or ""),
    )
    ctx.session.add(row)
    ctx.session.commit()
    add_notification(ctx.session, role="pm", case_id=ctx.case.id, kind="follow_up", message=f"Conflict open: {row.topic}")
    return ToolResult(output=f"conflict_id={row.id}\nstatus=open")


def tool_create_tickets(ctx, args):
    from app.agent.tools.registry import ToolResult

    blocked = _guard(ctx, "create_tickets", args)
    if blocked:
        return blocked
    created = []
    for item in args.get("tickets") or []:
        criteria = str(item.get("acceptance_criteria") or "").strip()
        if not criteria:
            return ToolResult(output="acceptance_criteria required", ok=False)
        row = Ticket(
            id=new_id("tix"),
            case_id=ctx.case.id,
            title=str(item.get("title") or "Ticket"),
            description=str(item.get("description") or ""),
            acceptance_criteria=criteria,
            assignee_role=str(item.get("assignee_role") or "engineer"),
            depends_on=str(item.get("depends_on") or ""),
            validation_check=str(item.get("validation_check") or "manual"),
        )
        ctx.session.add(row)
        created.append(row.id)
    ctx.session.commit()
    return ToolResult(output="tickets=" + ",".join(created))


def tool_follow_up(ctx, args):
    from app.agent.tools.registry import ToolResult

    role = str(args.get("role") or "pm")
    message = str(args.get("message") or "")
    add_notification(ctx.session, role=role, case_id=ctx.case.id, kind="follow_up", message=message)
    add_message(ctx.session, ctx.case, "system", message)
    return ToolResult(output=f"follow_up sent to {role}")


def tool_validate_resolution(ctx, args):
    from app.agent.tools.registry import ToolResult

    accepted = bool(args.get("accepted"))
    notes = str(args.get("notes") or "")
    if not accepted:
        return tool_reopen_case(ctx, {"reason": notes or "requester rejected the resolution"})
    tickets = ctx.session.exec(select(Ticket).where(Ticket.case_id == ctx.case.id)).all()
    open_states = {"open", "in_progress", "blocked", "pending_confirmation"}
    if any(ticket.status in open_states for ticket in tickets):
        return ToolResult(output="tickets still open")
    if ctx.case.status == "in_progress":
        transition(ctx.case, "resolved")
    ctx.case.resolution = notes
    ctx.session.add(ctx.case)
    ctx.session.commit()
    return ToolResult(output="resolved", user_message=notes or "Resolution accepted.", pause=True, terminal=True)


def tool_reopen_case(ctx, args):
    from app.agent.tools.registry import ToolResult

    reason = str(args.get("reason") or "reopened")
    if ctx.case.status != "reopened":
        transition(ctx.case, "reopened")
    ctx.case.resolution = reason
    ctx.session.add(ctx.case)
    ctx.session.commit()
    add_message(ctx.session, ctx.case, "system", f"Reopened: {reason}")
    return ToolResult(output=reason, user_message=f"Reopened: {reason}", pause=True, terminal=True)


def tool_resolve_case(ctx, args):
    from app.agent.tools.registry import ToolResult

    resolution_type = str(args.get("resolution_type") or "")
    clf = ctx.session.exec(
        select(Classification).where(Classification.case_id == ctx.case.id, Classification.superseded_by == "")
    ).first()
    if resolution_type == "working_as_designed" and clf and clf.type == "bug":
        return ToolResult(output="working_as_designed is rejected while type is bug", ok=False)
    if resolution_type == "fixed" and clf and clf.type == "bug":
        approved = ctx.session.exec(
            select(PrRecord).where(PrRecord.case_id == ctx.case.id, PrRecord.status == "approved")
        ).first()
        if approved is None:
            return ToolResult(output="a bug cannot be resolved as fixed without an approved PR record", ok=False)
    summary = str(args.get("summary") or "")
    transition(ctx.case, "resolved")
    ctx.case.resolution = f"{resolution_type}: {summary}"
    ctx.session.add(ctx.case)
    ctx.session.commit()
    return ToolResult(output=ctx.case.resolution, user_message=ctx.case.resolution, pause=True, terminal=True)


def _safe_sandbox_path(relative: str) -> Path:
    if not relative or relative.startswith("/") or ".." in Path(relative).parts:
        raise ValueError("path escapes the sandbox")
    path = (SANDBOX_ROOT / relative).resolve()
    if SANDBOX_ROOT.resolve() not in path.parents and path != SANDBOX_ROOT.resolve():
        raise ValueError("path escapes the sandbox")
    if not path.is_file():
        raise ValueError("file not found")
    return path


def _prd_content(ctx, fields) -> tuple[dict, str | None]:
    from app.audit import record

    content = _normalize_fields(fields or {})
    missing = [name for name in PRD_FIELDS if name != "open_questions" and not content[name]["value"].strip()]
    pending = _prd_retry_pending(ctx)
    if missing and not pending:
        listed = ", ".join(missing)
        message = (
            "Missing PRD fields: " + listed + ". "
            "Fill them on the next draft. If they stay empty, each one is recorded as an open question."
        )
        record(
            ctx.session,
            case_id=ctx.case.id,
            kind="prd_fields",
            tool_name="draft_prd",
            output_obj={"awaiting_retry": True, "missing": missing, "message": message},
        )
        return content, message
    if missing:
        listed = ", ".join(missing)
        for name in missing:
            content[name] = {"value": f"open question: {name} was not stated", "tag": "assumption"}
        previous = content["open_questions"]["value"].strip()
        note = "Open questions not stated by the requester: " + listed
        content["open_questions"] = {"value": (previous + "\n" + note).strip() if previous else note, "tag": "assumption"}
        record(
            ctx.session,
            case_id=ctx.case.id,
            kind="prd_fields",
            tool_name="draft_prd",
            output_obj={"awaiting_retry": False, "missing": missing, "message": note},
        )
    return content, None


def _prd_retry_pending(ctx) -> bool:
    from app.models import AuditEvent

    rows = ctx.session.exec(
        select(AuditEvent).where(AuditEvent.case_id == ctx.case.id, AuditEvent.kind == "prd_fields")
    ).all()
    if not rows:
        return False
    try:
        payload = json.loads(rows[-1].output_json or "{}")
    except json.JSONDecodeError:
        return False
    return bool(payload.get("awaiting_retry"))


def _normalize_fields(fields: dict) -> dict:
    content = {}
    for name in PRD_FIELDS:
        raw = fields.get(name) or {"value": "", "tag": "assumption"}
        if isinstance(raw, str):
            raw = {"value": raw, "tag": "assumption"}
        tag = raw.get("tag") if raw.get("tag") in {"confirmed", "assumption"} else "assumption"
        content[name] = {"value": str(raw.get("value") or ""), "tag": tag}
    return content


def _normalize_decisions(items: list[dict]) -> list[dict]:
    cleaned = []
    for item in items:
        tag = item.get("tag") if item.get("tag") in {"confirmed", "assumption"} else "confirmed"
        if tag == "assumption" and item.get("locked"):
            raise ValueError("assumptions cannot be locked")
        cleaned.append(
            {
                "key": str(item.get("key") or "decision"),
                "statement": str(item.get("statement") or ""),
                "value": str(item.get("value") or ""),
                "tag": tag,
                "locked": False,
            }
        )
    return cleaned


TOOLS = {
    "ask_user": tool_ask_user,
    "search_knowledge": tool_search_knowledge,
    "find_duplicates": tool_find_duplicates,
    "query_sandbox_db": tool_query_sandbox_db,
    "read_logs": tool_read_logs,
    "read_code": tool_read_code,
    "read_config": tool_read_config,
    "reproduce_issue": tool_reproduce_issue,
    "set_fact": tool_set_fact,
    "propose_patch": tool_propose_patch,
    "run_tests": tool_run_tests,
    "create_pr_record": tool_create_pr_record,
    "request_approval": tool_request_approval,
    "escalate": tool_escalate,
    "draft_prd": tool_draft_prd,
    "update_prd": tool_update_prd,
    "record_conflict": tool_record_conflict,
    "create_tickets": tool_create_tickets,
    "follow_up": tool_follow_up,
    "validate_resolution": tool_validate_resolution,
    "reopen_case": tool_reopen_case,
    "resolve_case": tool_resolve_case,
}
