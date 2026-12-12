from __future__ import annotations

import json
import re
import time

from app.agent.questions import REQUIRED, filled
from app.llm import LLMResult

TYPES = ["bug", "feature", "enhancement", "config_ops", "duplicate"]

DASH_FIXED = '''
def collection_total(conn: sqlite3.Connection, as_of_date: str) -> float:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT t.id AS id,
               t.amount AS amount,
               t.status AS status,
               COALESCE(SUM(a.amount), 0) AS allocated
        FROM transactions t
        LEFT JOIN payment_allocations a ON a.transaction_id = t.id
        WHERE t.txn_date <= ?
          AND t.txn_type IN ('payment', 'partial_payment')
        GROUP BY t.id
        """,
        (as_of_date,),
    ).fetchall()
    total = 0.0
    for row in rows:
        if row["status"] == "reversed":
            continue
        total += float(row["amount"])
    return round(total, 2)
'''.strip() + '\n'

TZ_PLUS_5_FN = '''
def business_date(posted_at: datetime, tz_name: str = "Asia/Kolkata") -> date:
    if posted_at.tzinfo is not None:
        posted_at = posted_at.replace(tzinfo=None)
    return (posted_at + timedelta(hours=5)).date()
'''.strip() + '\n'

TZ_PLUS_530_FN = '''
def business_date(posted_at: datetime, tz_name: str = "Asia/Kolkata") -> date:
    if posted_at.tzinfo is not None:
        posted_at = posted_at.replace(tzinfo=None)
    return (posted_at + timedelta(hours=5, minutes=30)).date()
'''.strip() + '\n'

QUESTIONS = {
    "expected_behavior": "What number or behaviour did you expect to see, and where?",
    "actual_behavior": "What does the system show instead, and for which date or account set?",
    "scope_who": "Who is affected: every agent, one team, or a specific customer segment?",
    "success_metric": "What measure should move, and by how much? I will not treat the word productivity as a metric.",
    "business_problem": "What business problem are we solving, as opposed to the solution you have in mind?",
    "affected_users": "Which users are affected, and roughly how many?",
    "exact_constraint": "What exact limit is being enforced, and does in-policy use still work?",
    "module": "Which part of the product is this: dashboard, dialer, WhatsApp, reports, collections, or agent tools?",
}


def _clause(text: str, phrase: str) -> str:
    match = re.search(re.escape(phrase) + r"\s*(.+?)\.", text, re.I | re.S)
    return match.group(1).strip() if match else ""


def _sentence_with(text: str, token: str) -> str:
    parts = re.split(r"(?<=[.])\s+", text.strip())
    for part in parts:
        if token.lower() in part.lower():
            return part.strip()
    return ""


def extract_facts(text: str) -> list[dict]:
    facts: list[dict] = []
    seen = set()

    def add(key: str, value: str, confidence: float = 0.9, status: str = "confirmed") -> None:
        value = (value or "").strip()
        if not key or not value or key in seen:
            return
        seen.add(key)
        facts.append({"key": key, "value": value, "confidence": confidence, "status": status})

    lowered = text.lower()
    if "dashboard" in lowered:
        add("module", "dashboard")
    if re.search(r"\bdialer\b", lowered):
        add("module", "dialer")
    if "1650" in text:
        add("expected_behavior", "total collected 1650.00", 0.95)
    if "2800" in text:
        add("actual_behavior", "dashboard shows 2800.00", 0.95)
    if "all loans" in lowered:
        add("scope_who", "all loans")
    if "collection calling agents" in lowered or "collection agents" in lowered:
        add("affected_users", "collection agents")
        add("scope_who", "collection agents")
    if "ops analysts" in lowered:
        add("affected_users", "ops analysts")
    if "ptp" in lowered:
        add("success_metric", _sentence_with(text, "ptp") or "higher PTP per agent per day")
    problem = _clause(text, "business problem is")
    if problem:
        add("business_problem", problem)
    if "without rework" in lowered:
        add("success_metric", "weekly CSV used without rework", 0.85)
    success = _clause(text, "Success is")
    if success:
        add("success_metric", success)
    constraint = _clause(text, "exact constraint is")
    if constraint:
        add("exact_constraint", constraint)
    if "after 7 pm" in lowered and "block" in lowered:
        add("exact_constraint", "calls blocked after 7 PM", 0.8)
        add("actual_behavior", "dialer blocks calls after 7 PM", 0.8)
    if "i expected calls to connect after 7 pm" in lowered:
        add("expected_behavior", "I expected calls to connect after 7 PM.")
    if "2026-03-15" in text and "16 march" in lowered:
        add("expected_behavior", "India business date 2026-03-16", 0.95)
        add("actual_behavior", "system showed 2026-03-15", 0.95)
        add("scope_who", "that payment", 0.9)
        add("module", "reports", 0.8)
    if "dialer limit" in lowered:
        add("exact_constraint", "dialer calling limit", 0.85)
    if "west-coast" in lowered or "west coast" in lowered:
        add("business_impact", "west-coast customers", 0.6, "assumed")
    return facts


def detect(user_texts: list[str]) -> str:
    text = " ".join(user_texts).lower()
    if "after 8 pm" in text:
        return "evening_add"
    if "after 7 pm" in text:
        return "s3"
    if "business date" in text or "6:30" in text:
        return "s5"
    if "csv" in text or "gross collection" in text:
        return "s4"
    if "productivity" in text:
        return "s2"
    if "dashboard" in text and any(token in text for token in ("incorrect", "wrong", "1650", "2800")):
        return "s1"
    return "generic"


def _alts(primary: str, confidence: float, **extra: float) -> dict:
    values = {name: 0.05 for name in TYPES}
    values.update(extra)
    values[primary] = confidence
    return values


def _ready(facts: dict, type_: str) -> bool:
    return all(filled(facts, slot) for slot in REQUIRED[type_])


def _packet(type_: str, confidence: float, rationale: str, refs: list[str], would: str, **extra: float) -> dict:
    return {
        "type": type_,
        "confidence": confidence,
        "rationale": rationale,
        "evidence_refs": refs,
        "alternatives": _alts(type_, confidence, **extra),
        "would_change_if": would,
    }


def classify(observation: dict) -> dict:
    scenario = detect(observation.get("user_texts") or [])
    facts = observation.get("facts") or {}
    tools = [item["tool"] for item in observation.get("tool_trace") or [] if item.get("ok")]
    corrections = observation.get("corrections") or []
    message_id = observation.get("latest_message_id") or "msg"
    if scenario == "evening_add":
        matched = next((item for item in corrections if item.get("right_decision") == "config_ops"), None)
        if matched:
            ready = _ready(facts, "config_ops")
            confidence = 0.91 if ready else 0.70
            return _packet(
                "config_ops",
                confidence,
                f"Followed correction {matched['id']}: {matched.get('reason', '')}",
                [matched["id"], message_id],
                "a compliance owner says the calling window is not policy",
                feature=0.40,
            )
        ready = _ready(facts, "feature")
        confidence = 0.82 if ready else 0.55
        return _packet(
            "feature",
            confidence,
            "The user asked to add evening calling, so this is framed as a feature.",
            [message_id],
            "a stored correction or the running calling window shows this is policy",
            config_ops=0.52,
        )
    if scenario == "s3":
        if "read_config" in tools and "search_knowledge" in tools:
            return _packet(
                "config_ops",
                0.94,
                "The running calling window ends at 19:00 and the TRAI business rule says the block is intentional. The fix-this wording was wrong.",
                ["config.yaml#calling_window_end", "kb_trai_window", message_id],
                "compliance approves a documented policy exception",
                bug=0.22,
            )
        ready = _ready(facts, "bug")
        confidence = 0.78 if ready else 0.62
        refs = [message_id]
        if (observation.get("signals") or {}).get("priors", {}).get("config_ops", 0) > 0:
            refs.append("signal:config_time")
        return _packet(
            "bug",
            confidence,
            "The user asked for a fix, so a defect is the leading hypothesis until the running config and the compliance rule are both checked.",
            refs,
            "the running calling window and a compliance rule show this block is intentional",
            config_ops=0.55,
        )
    if scenario == "s1":
        mismatch = any(
            item["tool"] == "reproduce_issue" and "verdict=mismatch" in item.get("output", "")
            for item in observation.get("tool_trace") or []
        )
        ready = _ready(facts, "bug")
        if not ready:
            confidence = 0.58
        else:
            confidence = 0.9 if mismatch else 0.8
        return _packet(
            "bug",
            confidence,
            "The dashboard total disagrees with an independent sum of non-reversed payments. A 2024 double-count write-up is a hypothesis to verify, not a duplicate closure.",
            [message_id, "kb_dash_2024"],
            "the independent sum matches the dashboard",
            duplicate=0.22,
            config_ops=0.08,
        )
    if scenario == "s5":
        ready = _ready(facts, "bug")
        return _packet(
            "bug",
            0.88 if ready else 0.6,
            "Posted timestamps after 18:30 UTC are stamped with the UTC calendar date instead of the business date.",
            [message_id],
            "business_date already converts the timestamp with the requested timezone",
        )
    if scenario == "s4":
        ready = _ready(facts, "feature")
        return _packet(
            "feature",
            0.86 if ready else 0.55,
            "CSV download does not exist. Ops stated a gross-collections layout. Conflicting finance and ops documents are both in force.",
            [message_id, "kb_ops_csv", "kb_fin_csv"],
            "finance and ops agree on one layout",
            enhancement=0.2,
        )
    if scenario == "s2":
        ready = _ready(facts, "feature")
        return _packet(
            "feature",
            0.86 if ready else 0.62,
            "In-call agent assist does not cover wrap-up, so this is a feature rather than an enhancement.",
            [message_id, "kb_assist", "kb_productivity"],
            "the request is only a change to the existing in-call script panel",
            enhancement=0.48 if not ready else 0.3,
        )
    scores = (observation.get("signals") or {}).get("priors") or {}
    leader = max(TYPES, key=lambda name: scores.get(name, 0))
    return _packet(leader, 0.4, "Not enough evidence for a firm classification.", [message_id], "the user names a module, a metric, or an expected result")


def _last_output(trace: list[dict], tool: str) -> str:
    for item in reversed(trace):
        if item.get("tool") == tool and item.get("ok"):
            return item.get("output") or ""
    return ""


def _prd_fields(problem: str, users: str, baseline: str, goals: str, solution: str, alternatives: str) -> dict:
    def field(value: str, tag: str) -> dict:
        return {"value": value, "tag": tag}

    return {
        "problem": field(problem, "confirmed"),
        "users": field(users, "confirmed"),
        "baseline": field(baseline, "assumption"),
        "goals_metrics": field(goals, "confirmed"),
        "proposed_solution": field(solution, "assumption"),
        "alternatives": field(alternatives, "assumption"),
        "non_goals": field("Do not increase dials per hour.", "confirmed"),
        "edge_cases": field("Agents must be able to reject a suggestion.", "assumption"),
        "open_questions": field("Equal-authority documents may still disagree.", "confirmed"),
        "dependencies": field("Calling window and agent_sessions data.", "assumption"),
        "acceptance_criteria": field(goals, "confirmed"),
    }


def _s2_prd(observation: dict) -> dict:
    facts = observation.get("facts") or {}
    baseline = _last_output(observation.get("tool_trace") or [], "query_sandbox_db") or "baseline pending"
    alternatives = (
        "1. Shorten after-call wrap-up with a checklist the agent confirms. Tied to wrap-up seconds and PTP.\n"
        "2. Suggested disposition codes to cut wrap-up. Tied to the same metrics.\n"
        "Rejected: more dials per hour. That does not reduce wrap-up and conflicts with the complaint constraint."
    )
    return {
        "tool": "draft_prd",
        "arguments": {
            "title": "Reduce wrap-up so PTP can rise",
            "fields": _prd_fields(
                facts.get("business_problem", {}).get("value", "wrap-up time"),
                facts.get("affected_users", {}).get("value", "collection calling agents"),
                baseline,
                facts.get("success_metric", {}).get("value", "PTP per agent per day up 20 percent"),
                "A wrap-up checklist. This is an assumption until design review.",
                alternatives,
            ),
            "decisions": [
                {
                    "key": "success_metric",
                    "statement": "Success is PTP per agent per day up 20 percent without more complaints.",
                    "value": "ptp_per_agent_day",
                    "tag": "confirmed",
                    "locked": False,
                },
                {
                    "key": "solution_shape",
                    "statement": "The first build is a wrap-up checklist.",
                    "value": "wrapup_checklist",
                    "tag": "assumption",
                    "locked": False,
                },
            ],
        },
    }


def _s4_prd(observation: dict) -> dict:
    facts = observation.get("facts") or {}
    return {
        "tool": "draft_prd",
        "arguments": {
            "title": "Collection CSV download",
            "fields": _prd_fields(
                facts.get("business_problem", {}).get("value", "ops retypes totals"),
                facts.get("affected_users", {}).get("value", "ops analysts"),
                "No CSV export exists. available_exports returns an empty list.",
                facts.get("success_metric", {}).get("value", "weekly CSV used without rework"),
                "Add a CSV download that follows the Ops layout.",
                "Keep the on-screen dashboard. Do not invent a second total.",
            ),
            "decisions": [
                {
                    "key": "export_basis",
                    "statement": "The CSV shows gross collections only, with reversals in a separate column.",
                    "value": "gross_separate",
                    "tag": "confirmed",
                    "locked": False,
                }
            ],
        },
    }


def _closing(text: str) -> dict:
    return {"thought": "pause for the user", "tool": "ask_user", "arguments": {"question": text}}


def next_action(observation: dict) -> dict:
    scenario = detect(observation.get("user_texts") or [])
    trace = observation.get("tool_trace") or []
    done = observation.get("tools_completed")
    if done is None:
        done = [item["tool"] for item in trace if item.get("ok")]
    latest = (observation.get("latest_user_text") or "").lower()
    prds = observation.get("prds") or []
    patches = observation.get("patches") or []
    prs = observation.get("pr_records") or []

    if scenario == "s2" and "create the engineering tickets" in latest:
        if any(item["tool"] == "create_tickets" and item.get("ok") for item in trace):
            return _closing("Two engineering tickets are open. Each acceptance test mentions PTP per agent per day.")
        return {
            "thought": "prd is approved",
            "tool": "create_tickets",
            "arguments": {
                "tickets": [
                    {
                        "title": "Show wrap-up baseline next to PTP",
                        "description": "Expose average wrap-up seconds and PTP from agent_sessions.",
                        "acceptance_criteria": "A reviewer can read average wrap-up and PTP per agent per day for the seeded week.",
                        "assignee_role": "engineer",
                        "validation_check": "manual",
                    },
                    {
                        "title": "After-call wrap-up checklist",
                        "description": "Agent-confirmed checklist aimed at cutting wrap-up.",
                        "acceptance_criteria": "Checklist can be accepted or rejected by the agent, and the success metric remains PTP per agent per day.",
                        "assignee_role": "engineer",
                        "validation_check": "manual",
                    },
                ]
            },
        }

    correction = next((item for item in observation.get("corrections") or [] if item.get("right_decision") == "config_ops"), None)
    if scenario == "evening_add" and correction:
        scenario = "s3"
    elif scenario == "evening_add":
        actions = [
            _s2_prd(observation) if False else {
                "tool": "draft_prd",
                "arguments": {
                    "title": "Evening calling",
                    "fields": _prd_fields(
                        "West-coast customers are unreachable before 7 PM.",
                        "collection agents",
                        "Calling window currently ends at 19:00.",
                        "Reach west-coast customers.",
                        "Add evening calling.",
                        "This draft follows the user's add wording and does not apply a correction.",
                    ),
                    "decisions": [],
                },
            },
            {"tool": "request_approval", "arguments": {"kind": "prd", "target_id": "", "summary": "PRD for evening calling"}},
            _closing("I drafted this as a feature because the request said add. I have not changed the calling window."),
        ]
        return _advance(actions, done, prds, patches, prs, observation)

    actions = _plan(scenario, observation)
    return _advance(actions, done, prds, patches, prs, observation)


def _plan(scenario: str, observation: dict) -> list[dict]:
    if scenario == "s1":
        return [
            {"tool": "search_knowledge", "arguments": {"query": "collection dashboard total partial reversal"}},
            {"tool": "reproduce_issue", "arguments": {"check": "dashboard_total", "as_of": "2026-03-31"}},
            {"tool": "read_logs", "arguments": {"pattern": "dashboard"}},
            {"tool": "read_code", "arguments": {"path": "collections_app/dashboard.py"}},
            {
                "tool": "propose_patch",
                "arguments": {
                    "hypothesis": "Allocations are added on top of the payment and reversed rows are included.",
                    "relative_path": "collections_app/dashboard.py",
                    "function_name": "collection_total",
                    "new_function": DASH_FIXED,
                    "rationale": "Count each non-reversed payment once.",
                },
            },
            {"tool": "run_tests", "arguments": {}},
            {"tool": "create_pr_record", "arguments": {"patch_id": "", "summary": "Count non-reversed collections once."}},
            {"tool": "request_approval", "arguments": {"kind": "patch", "target_id": "", "summary": "Dashboard total patch is ready for an engineer."}},
            _closing("The dashboard total is 2800.00 and an independent sum of non-reversed payments is 1650.00. The patch passes the spec test in a temp copy. Production sandbox files were not modified. An engineer needs to approve the patch record."),
        ]
    if scenario == "s2":
        return [
            {"tool": "search_knowledge", "arguments": {"query": "agent productivity wrap-up"}},
            {
                "tool": "query_sandbox_db",
                "arguments": {
                    "sql": (
                        "SELECT ROUND(AVG(wrapup_seconds), 1) AS avg_wrapup_seconds, "
                        "ROUND(AVG(idle_seconds), 1) AS avg_idle_seconds, "
                        "ROUND(AVG(ptp), 1) AS avg_ptp FROM agent_sessions"
                    )
                },
            },
            _s2_prd(observation),
            {"tool": "request_approval", "arguments": {"kind": "prd", "target_id": "", "summary": "PRD for wrap-up and PTP."}},
            _closing("I defined the metric as PTP per agent per day and pulled wrap-up and idle baselines from agent_sessions. Alternatives are tied to wrap-up. More dials are rejected. Assumptions are not locked. A PM needs to approve before tickets exist."),
        ]
    if scenario == "s3":
        return [
            {"tool": "search_knowledge", "arguments": {"query": "calling window TRAI compliance"}},
            {"tool": "read_config", "arguments": {}},
            {"tool": "read_logs", "arguments": {"pattern": "dialer"}},
            {"tool": "read_code", "arguments": {"path": "collections_app/dialer.py"}},
            {"tool": "reproduce_issue", "arguments": {"check": "calling_window"}},
            {
                "tool": "request_approval",
                "arguments": {
                    "kind": "rule_change",
                    "target_id": observation.get("case_id") or "",
                    "summary": "Compliance admin decision: keep or except the 19:00 calling window. No code patch.",
                },
            },
            _closing("This is a compliance configuration, not a defect. config.yaml calling_window_end is 19:00 and the TRAI rule matches the dialer block. I did not patch code. An admin can approve or reject a rule change; the file will stay unchanged either way."),
        ]
    if scenario == "s4":
        return [
            {"tool": "search_knowledge", "arguments": {"query": "CSV export gross net reversals"}},
            {"tool": "read_code", "arguments": {"path": "collections_app/reports.py"}},
            _s4_prd(observation),
            {"tool": "request_approval", "arguments": {"kind": "prd", "target_id": "", "summary": "Ops gross-export PRD. Finance disagrees in a same-rank document."}},
            _closing("I drafted the Ops layout as a confirmed, unlocked decision and surfaced the equal-authority finance document. I did not pick a winner."),
        ]
    if scenario == "s5":
        return [
            {"tool": "search_knowledge", "arguments": {"query": "business date settlement timezone"}},
            {"tool": "reproduce_issue", "arguments": {"check": "business_date"}},
            {"tool": "read_logs", "arguments": {"pattern": "settlement"}},
            {"tool": "read_code", "arguments": {"path": "collections_app/settlement.py"}},
            {
                "tool": "propose_patch",
                "arguments": {
                    "hypothesis": "IST is five hours ahead of UTC, so add five hours before taking the date.",
                    "relative_path": "collections_app/settlement.py",
                    "function_name": "business_date",
                    "new_function": TZ_PLUS_5_FN,
                    "rationale": "Naive five-hour offset.",
                },
            },
            {"tool": "run_tests", "arguments": {}},
            {
                "tool": "propose_patch",
                "arguments": {
                    "hypothesis": "The India offset is 5 hours 30 minutes for every timestamp, ignoring tz_name.",
                    "relative_path": "collections_app/settlement.py",
                    "function_name": "business_date",
                    "new_function": TZ_PLUS_530_FN,
                    "rationale": "Hardcoded IST offset.",
                },
            },
            {"tool": "run_tests", "arguments": {}},
            {
                "tool": "escalate",
                "arguments": {
                    "reason": "Two timezone patches failed the spec.",
                    "investigation_summary": "A plus-five-hour patch misses the 18:45 UTC half-hour case. A hardcoded plus-5:30 patch ignores tz_name and fails America/New_York.",
                },
            },
        ]
    assumptions = observation.get("assumptions") or []
    return [
        _closing(
            "I am proceeding with explicit assumptions ("
            + (", ".join(assumptions) if assumptions else "none")
            + ") and I need a narrower request before I change anything."
        )
    ]


def _advance(actions, done, prds, patches, prs, observation) -> dict:
    index = 0
    for tool in done:
        if index < len(actions) and actions[index]["tool"] == tool:
            index += 1
    if index >= len(actions):
        return _closing("I have nothing further to do on this turn.")
    action = json.loads(json.dumps(actions[index]))
    args = action.setdefault("arguments", {})
    if action["tool"] == "request_approval" and not args.get("target_id"):
        if args.get("kind") == "prd" and prds:
            args["target_id"] = prds[-1]["id"]
        elif args.get("kind") == "patch" and prs:
            args["target_id"] = prs[-1]["id"]
        elif args.get("kind") == "rule_change":
            args["target_id"] = observation.get("case_id") or ""
    if action["tool"] == "create_pr_record" and not args.get("patch_id") and patches:
        args["patch_id"] = patches[-1]["id"]
    if action["tool"] == "draft_prd" and action["arguments"].get("title") == "Reduce wrap-up so PTP can rise":
        action = _s2_prd(observation)
    action.setdefault("thought", action["tool"])
    return {"thought": action.get("thought", action["tool"]), "tool": action["tool"], "arguments": action["arguments"]}


class MockLLM:
    def complete(self, *, purpose: str, messages: list[dict], observation: dict) -> LLMResult:
        started = time.perf_counter()
        if purpose == "check_contradiction":
            pre = observation.get("phrase_pre_signal") or []
            decisions = observation.get("locked_decisions") or []
            if not pre:
                payload = {"contradicts": False, "decision_key": "", "rationale": "The message does not change a locked decision."}
            else:
                key = pre[0]
                chosen = next((item for item in decisions if item.get("key") == key), decisions[0] if decisions else {})
                payload = {
                    "contradicts": True,
                    "decision_key": key,
                    "position_b": observation.get("latest_user_text") or "",
                    "rationale": "The phrase pre-signal matches a locked decision and the message asks for the opposite outcome.",
                    "statement": chosen.get("statement", ""),
                }
        elif purpose == "extract_facts":
            payload = {"facts": extract_facts(observation.get("latest_user_text") or "")}
        elif purpose == "phrase_question":
            challenge = observation.get("challenge")
            if challenge:
                question = (
                    f"This contradicts a recorded fact ({challenge['slot']} = {challenge['old']}). "
                    f"The new statement says {challenge['new']}. Which one should I keep, and what evidence supports it?"
                )
            else:
                slot = observation.get("selected_slot") or "module"
                question = QUESTIONS.get(slot, f"Could you clarify {slot}?")
            payload = {"question": question}
        elif purpose == "classify":
            payload = classify(observation)
        else:
            payload = next_action(observation)
        text = json.dumps(payload)
        blob = json.dumps(messages)
        latency_ms = int((time.perf_counter() - started) * 1000)
        return LLMResult(
            text=text,
            tokens_in=max(1, len(blob) // 4),
            tokens_out=max(1, len(text) // 4),
            latency_ms=latency_ms,
            model="mock",
            provider="mock",
        )
