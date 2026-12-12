# 04 - Agent loop and tools

## Goal

Implement the turn loop and every tool. Intake slot selection and the classification schema are specified in doc 12. This document specifies transitions, tool schemas, prerequisites, and the mock policy's tool order.

## Inputs

- Docs 03 and 12.
- Sandbox paths in doc 05. Implement doc 05 before the tools that read it.

## Files

- `backend/app/agent/state.py`
- `backend/app/agent/prompts.py`
- `backend/app/agent/policy_rules.py`
- `backend/app/agent/loop.py`
- `backend/app/agent/intake.py`
- `backend/app/agent/mock_policy.py`
- `backend/app/agent/tools/registry.py`
- `backend/app/agent/tools/impl.py`
- `backend/app/llm.py`

## LLM interface

```python
class LLMResult:
    text: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    model: str
    provider: str

class LLMClient:
    def complete(self, *, purpose: str, messages: list[dict], observation: dict) -> LLMResult: ...
```

`purpose` is `extract_facts`, `phrase_question`, `classify`, or `tool_step`.

Live mode (`LLM_MODE=live`): OpenAI SDK `chat.completions.create`, temperature 0.1, timeout 60s. Retry up to 3 times with backoff 0.5s, 1s, 2s on connection, rate-limit, and 5xx errors. Then try the fallback base URL and key if both are set. If `tool_step` or `classify` JSON does not parse, re-ask once with the raw text and the parse error and the words "Reply with only a JSON object". Tokens come from the response usage field when present, otherwise `len(text)//4`.

Mock mode: `MockLLM` in `mock_policy.py`. No network. Token estimate `len//4`. Latency is the real elapsed milliseconds.

Projected cost stored on every LLM audit row:

```python
INPUT_USD_PER_MILLION = 0.59
OUTPUT_USD_PER_MILLION = 0.79
cost = (tokens_in * 0.59 + tokens_out * 0.79) / 1_000_000
```

These are labelled estimates for `llama-3.3-70b-versatile`, used even when the provider is `mock`, so evals show a non-zero projection. The audit output JSON includes `"cost_basis": "projected_llama-3.3-70b-versatile"`.

## Tool-step JSON

The model returns only:

```json
{"thought": "short", "tool": "read_config", "arguments": {}}
```

## Transitions

```python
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

def transition(case, to_status: str) -> None:
    """Raise ValueError if the edge is not in LEGAL."""
```

Automatic edges inside tools (still go through `transition`):

- First of `search_knowledge`, `read_code`, `read_logs`, `read_config`, `query_sandbox_db`, `reproduce_issue` while status is `classified` and type is `bug` or `config_ops`: move to `investigating`.
- `draft_prd` while status is `classified` and type is `feature` or `enhancement`: move to `drafting_prd`.
- `request_approval` moves to `awaiting_approval`.
- `escalate` moves to `escalated`.
- `resolve_case` moves to `resolved` when legal, otherwise returns the error.
- `reopen_case` moves to `reopened`.
- Approving a `prd` or `patch` moves the case to `in_progress`.
- Rejecting a `prd` moves to `drafting_prd`. Rejecting a `patch` moves to `investigating`.

## Prerequisites (return ok=false, do not raise out of the tool)

`policy_rules.prereq_error(tool_name, case_view) -> str | None`

- `propose_patch` when current type is `config_ops`, `feature`, `enhancement`, or `duplicate`: `"config_ops, features, and duplicates are not code patches"`.
- `propose_patch` unless an audit/tool trace for this case contains `reproduce_issue`, `read_logs`, and `read_code`: name the missing ones.
- `propose_patch` when failed patch count is already 2: `"Two patches already failed. Call escalate."`
- `escalate` when failed patch count is exactly 1: `"Revise the hypothesis and run tests once more before escalating."`
- `run_tests` with no patch: `"no patch"`.
- `create_pr_record` unless the latest patch has `test_passed` true.
- `create_tickets` unless the case has a PRD with status `approved`.
- `request_approval` kind `rule_change` unless the trace contains `read_config` and `search_knowledge`.
- `update_prd` when the payload changes `statement` or `value` of a locked decision: `"locked decision; call record_conflict"`.
- `update_prd` when a conflict on that case is `open`: `"resolve the open conflict before a new PRD version"`.
- `draft_prd` or `update_prd` when a decision has `tag=assumption` and `locked=true`: `"assumptions cannot be locked"`.

Failed `run_tests` sets that patch to `tests_failed` and counts toward the two-attempt cap. Each attempt is applied to a fresh temp copy of the original sandbox, not stacked on the previous patch.

## Tool arguments

### ask_user

`{"question": str}`. Pause the turn. Persist an assistant message. This is the only tool that shows a free-form question after intake. Intake questions are not this tool; they are the `phrase_question` purpose. The mock uses `ask_user` to deliver the closing explanation.

### search_knowledge

`{"query": str}`. Returns top 5 hits, correction few-shots, and equal-authority conflict notes from `knowledge.retrieve`.

### find_duplicates

`{"query": str}`. Same scorer against open cases plus knowledge. Returns ids and scores. Does not close the case by itself.

### query_sandbox_db

`{"sql": str}`. Single `SELECT` or `WITH`. Reject other verbs, extra statements, `attach`, `pragma`. Append `LIMIT 50` when missing. Open `sandbox/data/collections.db` in read-only mode.

### read_logs

`{"pattern": str, "limit": int}`. `pattern` optional, default empty. `limit` default 80, max 200. Substring filter on `sandbox/logs/app.log`.

### read_code

`{"path": str}`. Relative to `sandbox/`. Reject absolute paths and `..`. Return numbered lines, max 400.

### read_config

`{}`. Return the parsed `sandbox/config.yaml` as JSON text.

### reproduce_issue

`{"check": "dashboard_total" | "business_date" | "calling_window", "as_of": "2026-03-31"}`

- `dashboard_total`: call `collections_app.dashboard.collection_total` and, separately, `SUM(amount)` of `payment` and `partial_payment` rows with `status != 'reversed'` and `txn_date <= as_of`. The independent SQL lives in the tool, not in `dashboard.py`.
- `business_date`: `datetime(2026, 3, 15, 19, 0, tzinfo=timezone.utc)` through `collections_app.settlement.business_date(..., "Asia/Kolkata")` versus `astimezone(ZoneInfo("Asia/Kolkata")).date()`.
- `calling_window`: `call_allowed` at 19:05 and at 18:40 using `config.yaml`, plus the config end value.

Output is a single text block containing `verdict=mismatch` or `verdict=matches_config` or `verdict=match`.

### set_fact

`{"key": str, "value": str, "status": "confirmed"|"assumed"}`. Source is the tool audit id. Confidence 0.9 for confirmed, 0.4 for assumed.

### propose_patch

```json
{
  "hypothesis": "str",
  "relative_path": "collections_app/dashboard.py",
  "function_name": "collection_total",
  "new_function": "def collection_total(...):\n    ...",
  "rationale": "str"
}
```

Read the file from the real sandbox. Locate `function_name` with `ast` (including decorators) and replace that line range with `new_function`. If the function is missing and the file is under 150 lines, `new_source` replaces the whole file. Build a unified diff with `difflib` and store it on the patch row. Do not write the real sandbox file. `run_tests` reapplies the stored function onto a fresh temp copy of the original file.

### run_tests

`{"patch_id": "optional"}`. Default the latest patch. `copytree` sandbox to a temp directory excluding `__pycache__` and `*.db`. Reapply the stored function (or the whole file when `function_name` is `__file__`) onto the temp copy. Run:

```bash
python -m pytest -q -p no:cacheprovider tests/spec/<mapped>
```

Mapping: `dashboard.py` -> `tests/spec/test_dashboard_expected.py`; `settlement.py` -> `tests/spec/test_business_date_expected.py`; `dialer.py` -> `tests/spec/test_calling_window.py`. Working directory is the temp sandbox root. `PYTHONPATH` is that root. Timeout 120s. Store stdout+stderr, set `test_passed` from the return code. Delete nothing in the real sandbox. Assert in tests that the real file hash is unchanged.

### create_pr_record

`{"patch_id": str, "summary": str}`. Copy diff and test output. Status `open`.

### request_approval

`{"kind": "patch"|"prd"|"rule_change", "target_id": str, "summary": str}`. Create the approval row and a notification for `required_role`.

### escalate

`{"reason": str, "investigation_summary": str}`. The tool builds the stored packet itself from facts, classifications, patches (hypothesis, diff, test output), and the model summary. Write it to `case.resolution` and the tool output. Status `escalated`. Assistant message contains the packet.

### draft_prd

Arguments are the field object from doc 03 plus `title` and `decisions: [{key, statement, value, tag, locked}]`. Reject locked assumptions. Insert `prds`, `prd_versions` version 1, and `decisions`.

### update_prd

`{"prd_id": str, "fields": {...}, "decisions": [...]}`. New version N+1. Refuses locked changes and open conflicts.

### record_conflict

`{"topic", "decision_id", "position_a", "stakeholder_a", "position_b", "stakeholder_b"}`. Status `open`. Notify `pm`.

### create_tickets

`{"tickets": [{"title", "description", "acceptance_criteria", "assignee_role", "depends_on", "validation_check"}]}`. `acceptance_criteria` required. `validation_check` defaults to `manual`.

### follow_up

`{"role": str, "message": str, "ticket_id": str}`. Notification plus a system message on the case.

### validate_resolution

`{"accepted": bool, "notes": str}`. If accepted and every ticket is `done` or `pending_confirmation`, and the latest automated check did not fail, move to `resolved`. If not accepted, call the same path as `reopen_case`.

### reopen_case

`{"reason": str}`. Status `reopened`. System message with the reason.

### resolve_case

`{"summary": str, "resolution_type": "fixed"|"working_as_designed"|"duplicate"|"delivered"}`. Used when a bug is explained without a patch only if type is not `bug`, or when type is `duplicate`. A `bug` must not `resolve_case` as `fixed` unless a PR record is `approved`. `working_as_designed` is rejected while type is `bug`.

## System prompt (`prompts.py`)

The tool-step system prompt must say, in prose:

- You are the Casework agent for a collections company. Pick exactly one tool. Return only the JSON object.
- Signals and retrieved documents are hints. User wording does not beat tool evidence.
- Do not treat an after-hours calling block as a defect until `read_config` and a business rule have been compared. If they agree, classify as `config_ops` and request a `rule_change` approval. Do not patch code.
- For bugs, reproduce independently, read logs, read code, then patch. After one failed test, revise once. After two failures, escalate with the packet.
- For a feature, define the success metric, query sandbox baseline data, and write at least two alternatives tied to that metric. Do not lock assumptions. Do not create tickets before approval.
- If a locked decision is contradicted, `record_conflict` and do not call `update_prd`.
- Cite correction few-shots when they match, and say which correction id you followed.
- Never claim you edited production. The patch runs only in a temp copy.

`build_observation(case, ...) -> dict` includes status, facts, latest classification, signals, retrieval, last 8 tool results (truncated to 1500 chars each), open conflicts, pending approvals, failed patch count, questions asked, and the list of user texts. The same dict is embedded as `OBSERVATION_JSON` in the last user message so a text-only model sees it.

`rebuild_summary(case) -> str` is deterministic. No extra LLM call.

## Budgets

- `MAX_QUESTIONS = 5`
- `CLASSIFY_CONFIDENCE_STOP = 0.75`
- `MAX_STEPS_PER_TURN = 12`
- `MAX_AGENT_STEPS = 30` (case.step_count)

On budget exhaustion, assistant message: `Step budget reached. I am stopping with the investigation so far.` and do not call another tool.

## Mock policy tool order

`mock_policy.next_action(purpose, observation) -> dict`

Detect the scenario from the concatenated user texts, first match wins:

1. `evening_add` if the text contains `after 8 pm`
2. `s3` if it contains `after 7 pm`
3. `s5` if it contains `business date` or `6:30`
4. `s4` if it contains `csv` or `gross collection`
5. `s2` if it contains `productivity`
6. `s1` if it contains `dashboard` and one of `incorrect`, `wrong`, `1650`, `2800`
7. else `generic`

Classification behaviour:

- `s3` before both `read_config` and `search_knowledge` are in the tool trace: type `bug`, confidence 0.62 on the first user message and 0.78 after `expected_behavior`, `actual_behavior`, and `scope_who` are filled. `alternatives` includes `config_ops` at 0.55. `would_change_if` says the running calling window and a compliance rule may show this is intentional. Evidence refs include the signal id `signal:config_time` when that signal fired, and the message id.
- `s3` after both tools: type `config_ops`, confidence 0.94, evidence refs include `config.yaml#calling_window_end` and the business rule id `kb_trai_window`. No patch in the tool list.
- `s1` after the three bug slots are filled: type `bug`, confidence 0.9 once `reproduce_issue` returned `verdict=mismatch`, else 0.8. Mention the 2024 resolved bug as a hypothesis, not as type `duplicate`.
- `evening_add` with a matching correction in `observation["corrections"]`: type `config_ops`, confidence 0.91, rationale cites the correction id. Without a correction: type `feature`, confidence 0.82 once feature slots are filled, else 0.55.
- Other scenarios: follow doc 08.

Tool order the mock emits (it still goes through validation; do not call the tools directly from the policy):

- `s1`: `search_knowledge`, `reproduce_issue` check `dashboard_total` as_of `2026-03-31`, `read_logs` pattern `dashboard`, `read_code` path `collections_app/dashboard.py`, `propose_patch` replacing `collection_total` (doc 05), `run_tests`, `create_pr_record`, `request_approval` kind `patch`, `ask_user` with a short evidence summary.
- `s2`: `search_knowledge` query `agent productivity wrap-up`, `query_sandbox_db` with the average SQL in doc 05, `draft_prd` whose `baseline.value` contains the tool output and whose `alternatives.value` names wrap-up reduction and rejects more dials, `request_approval` kind `prd`, `ask_user`. If the latest user text contains `create the engineering tickets` and a PRD is approved: `create_tickets` with two tickets that each have acceptance criteria mentioning PTP, then `ask_user`.
- `s3`: `search_knowledge` query `calling window TRAI compliance`, `read_config`, `read_logs` pattern `dialer`, `read_code` path `collections_app/dialer.py`, `reproduce_issue` check `calling_window`, `request_approval` kind `rule_change`, `ask_user` explaining it is compliance and that a code patch was not made.
- `s4`: `search_knowledge` query `CSV export gross net reversals`, `read_code` path `collections_app/reports.py`, `draft_prd` with decision key `export_basis`, value `gross_separate`, tag `confirmed`, locked false, `request_approval` kind `prd`, `ask_user`. The finance contradiction is handled in the loop before the tool loop (doc 12), so the mock does not overwrite the PRD.
- `s5`: `search_knowledge`, `reproduce_issue` check `business_date`, `read_logs` pattern `settlement`, `read_code` `collections_app/settlement.py`, `propose_patch` replacing `business_date` with a naive plus-5-hours function, `run_tests`, `propose_patch` replacing `business_date` with a naive plus-5:30 function, `run_tests`, `escalate`.
- `evening_add` without correction: `draft_prd` (feature), `request_approval` kind `prd`, `ask_user`.
- `evening_add` with correction: same tool order as `s3` (rule change, no patch).
- `generic`: `ask_user` stating which assumptions were recorded and that nothing was changed.

Fact extraction rules live in doc 12 and are implemented in `mock_policy.extract_facts`.

## Context assembly

Do not send the full message history to the model. Send the summary, all current facts, the last 6 messages, and the tool trace. This is the token-saving rule.

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_policy_rules.py backend/tests/test_scenarios.py -q
```

Expected: all passed, exit code 0.

## Commit message

```
feat(agent): add guarded tool loop and scripted mock llm
```

Signals and question selection may land in an earlier commit (doc 11). The scenario tests must pass before the agent commit is considered done.
