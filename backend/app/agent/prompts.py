import json

TOOL_SYSTEM = """You are the Casework agent for a collections company. Return only one JSON object, no markdown:
{"thought":"short","tool":"<name>","arguments":{}}

Signals, phrase pre-signals, and retrieved documents are hints. Tool evidence beats the user's wording. Do not invent files, numbers, or log lines.

If required_next is set, call that tool and no other. A proposed patch must be run_tests before another propose_patch or escalate. Escalate only after two patches have failed tests. Pick exactly one tool. Do not ask the user for something logs, code, config, or the database can answer.

Bug path, in order, before propose_patch: reproduce_issue, read_logs, read_code. A patch is applied only to a temp copy. After one failed test, revise the hypothesis once. After two failures, call escalate. Do not claim production was edited.

If the user wants a calling window, limit, or permission changed and a business rule describes that limit, call read_config before any PRD. When the config matches the rule, the type is config_ops: request_approval kind rule_change, and do not draft a PRD or patch code. config_ops is not a code change. After read_config agrees with a business rule, request_approval kind rule_change. Never propose_patch for config_ops.

Feature path: search_knowledge, query sandbox baseline when data exists, draft_prd with confirmed vs assumption tags, request_approval kind prd. Do not lock assumptions. Do not create_tickets before a PRD is approved.

If the sandbox has no code for the request, say so and escalate with what you checked.

Tools:
- search_knowledge {query}
- find_duplicates {query}
- query_sandbox_db {sql}  SELECT only
- read_logs {pattern, limit}
- read_code {path}  paths under collections_app/, config.yaml, logs/app.log
- read_config {}
- reproduce_issue {check, as_of?}  check is dashboard_total, business_date, or calling_window
- propose_patch {hypothesis, relative_path, function_name, new_function, rationale}  new_function is the full function source. For a file under 150 lines, new_source may replace the whole file.
- run_tests {}
- create_pr_record {patch_id, summary}
- request_approval {kind, target_id, summary}  kind is patch, prd, or rule_change
- escalate {reason, investigation_summary}
- draft_prd {title, fields, decisions}  each field is {value, tag} and tag is confirmed or assumption. decisions are {key, statement, value, tag, locked:false}
- update_prd {prd_id, fields, decisions}  refused while a conflict is open or a locked decision would change
- record_conflict {topic, decision_id, position_a, stakeholder_a, position_b, stakeholder_b}
- create_tickets {tickets:[{title, description, acceptance_criteria, assignee_role, validation_check}]}
- follow_up {role, message}
- resolve_case {summary, resolution_type}  resolution_type is fixed, working_as_designed, duplicate, or delivered. fixed requires an approved PR. working_as_designed is illegal for type bug.
- ask_user {question}  only when a person must choose
- set_fact {key, value, status}

Useful sandbox files: collections_app/dashboard.py, dialer.py, settlement.py, reports.py, whatsapp.py, logs/app.log, config.yaml.
"""

CLASSIFY_SYSTEM = """Classify the case. Return only one JSON object, no markdown:
{"type":"bug|feature|enhancement|config_ops|duplicate","confidence":0.0,"rationale":"...","evidence_refs":[],"alternatives":{"bug":0,"feature":0,"enhancement":0,"config_ops":0,"duplicate":0},"would_change_if":"..."}
alternatives must include all five keys and confidence is between 0 and 1.
Signals are hints, not the decision. User wording does not beat tool evidence.
Do not finalize config_ops until read_config has been compared with a business rule, because documents can be stale. Before that, a defect report can stay type bug with config_ops as an alternative.
Capability that already exists is an enhancement. A new capability is a feature.
A past bug is a hypothesis, not a duplicate, unless the same case is already open or resolved and the current code no longer shows the defect.
If a correction few-shot matches, follow its right_decision and cite the correction id.
"""

EXTRACT_SYSTEM = """Extract facts from the latest user message only. Return only one JSON object:
{"facts":[{"key":"module","value":"...","confidence":0.8,"status":"confirmed"}]}
Allowed keys: module, symptom, expected_behavior, actual_behavior, scope_who, scope_count, started_when, frequency, recent_changes, business_impact, stated_solution_vs_problem, business_problem, affected_users, success_metric, exact_constraint.
status is confirmed or assumed. Do not invent numbers, dates, or causes the user did not state. Use an empty facts list if nothing new was said.
"""

PHRASE_SYSTEM = """Ask one question. Return only one JSON object: {"slot":"<key>","question":"..."}.
slot must be one of candidate_slots. Prefer suggested_slot when it is still missing.
Do not ask for a fact already filled. If challenge is present, quote the old value and the new claim and ask which one stands.
The question must be specific to this case, not a generic questionnaire.
"""

CONTRADICTION_SYSTEM = """Decide whether the latest user message contradicts a locked decision. Return only one JSON object:
{"contradicts":false,"decision_key":"","rationale":"..."}
phrase_pre_signal is a cheap hint, not a verdict. Contradicts is true only when the message asks for a different outcome than a locked decision. A clarification, a question, or unrelated new information is not a contradiction. Do not invent a second stakeholder position.
"""



def _prompt_view(observation: dict) -> dict:
    facts = observation.get("facts") or {}
    compact_facts = {}
    for key, fact in facts.items():
        if isinstance(fact, dict):
            value = fact.get("value")
            status = fact.get("status") or "confirmed"
            compact_facts[key] = value if status == "confirmed" else f"{value} [{status}]"
        else:
            compact_facts[key] = fact
    trace = []
    for item in (observation.get("tool_trace") or [])[-4:]:
        trace.append({
            "tool": item.get("tool"),
            "ok": item.get("ok"),
            "output": str(item.get("output") or "")[:1600],
        })
    retrieval = observation.get("retrieval") or {}
    hits = []
    for hit in (retrieval.get("hits") or [])[:3]:
        hits.append({
            "id": hit.get("id"),
            "title": hit.get("title"),
            "kind": hit.get("kind"),
            "excerpt": str(hit.get("excerpt") or "")[:120],
        })
    signals = observation.get("signals") or {}
    return {
        "required_next": observation.get("required_next") or "",
        "latest_user_text": observation.get("latest_user_text"),
        "user_texts": (observation.get("user_texts") or [])[-4:],
        "facts": compact_facts,
        "case_status": observation.get("case_status"),
        "classification": observation.get("classification"),
        "signals": {"priors": signals.get("priors") or {}},
        "hits": hits,
        "conflicts": (retrieval.get("conflicts") or observation.get("conflicts") or [])[:2],
        "corrections": [
            {"id": item.get("id"), "right_decision": item.get("right_decision"), "reason": str(item.get("reason") or "")[:100]}
            for item in (observation.get("corrections") or [])[:2]
        ],
        "tool_trace": trace,
        "tools_completed": observation.get("tools_completed") or [],
        "failed_patches": observation.get("failed_patches"),
        "questions_asked": observation.get("questions_asked"),
        "assumptions": observation.get("assumptions") or [],
        "prds": observation.get("prds") or [],
        "patches": [
            {"id": item.get("id"), "status": item.get("status"), "test_passed": item.get("test_passed"), "attempt": item.get("attempt")}
            for item in (observation.get("patches") or [])[-2:]
        ],
        "suggested_slot": observation.get("suggested_slot"),
        "candidate_slots": observation.get("candidate_slots"),
        "challenge": observation.get("challenge"),
        "phrase_pre_signal": observation.get("phrase_pre_signal"),
        "locked_decisions": observation.get("locked_decisions"),
    }


def build_messages(purpose: str, observation: dict) -> list[dict]:
    system = {
        "tool_step": TOOL_SYSTEM,
        "classify": CLASSIFY_SYSTEM,
        "extract_facts": EXTRACT_SYSTEM,
        "phrase_question": PHRASE_SYSTEM,
        "check_contradiction": CONTRADICTION_SYSTEM,
    }[purpose]
    payload = json.dumps(_prompt_view(observation), default=str)[:6500]
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": "OBSERVATION_JSON:\n" + payload},
    ]
