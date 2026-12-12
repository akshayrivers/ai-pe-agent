# 12 - Intake, classification, and learning

## Goal

Implement hybrid intake. Do not train a classifier. There is no labelled production corpus, the evaluation will use unseen wording, and every classification must cite evidence.

## Inputs

- Doc 03 for columns.
- Doc 04 for the tool loop that runs after the stop rule.

## Files

- `backend/app/agent/signals.py` (pure functions, no database imports)
- `backend/app/agent/questions.py` (pure)
- `backend/app/agent/intake.py`
- `backend/app/knowledge.py`
- `backend/app/followups.py`
- `evals/cases/auto/.gitkeep`

## Signals

```python
BUG_RE = re.compile(r"not working|error|wrong|incorrect|not matching|slow", re.I)
FEATURE_RE = re.compile(r"\bneed\b|option to|should be able|\badd\b", re.I)
CONFIG_RE = re.compile(r"not allowed|after \d+ ?(pm|am)|limit|blocked|permission", re.I)
ENHANCE_RE = re.compile(r"improve|faster|better|enhance", re.I)
MODULES = ("dashboard", "dialer", "whatsapp", "reports", "collections", "agent")

def analyze(text: str, corpus: list[dict]) -> dict:
    """corpus items: {id, title, body, kind}.
    Returns {
      "priors": {"bug": float, "feature": float, "enhancement": float,
                 "config_ops": float, "duplicate": float},
      "entities": {"modules": [], "times": [], "numbers": [], "dates": []},
      "duplicate_candidates": [{"id", "score", "title"}]
    }
    """
```

Prior base: bug 0.15, feature 0.10, enhancement 0.05, config_ops 0.10, duplicate 0.05.

- If `BUG_RE` matches, add 0.55 to bug.
- If `FEATURE_RE` matches, add 0.50 to feature. Use the word-boundary pattern above so "adding" is not required; the word `add` must be a whole word so "addition" does not fire. `need` is a whole word.
- If `CONFIG_RE` matches, add 0.55 to config_ops.
- If `ENHANCE_RE` matches, add 0.35 to enhancement and 0.15 to feature.

Entities:

- modules: `\bmodule\b` case-insensitive against the text. `\bagent\b` must not match `agents`.
- times: `\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b`
- dates: `\b\d{4}-\d{2}-\d{2}\b`
- numbers: `\b\d+(?:\.\d+)?\b` capped at 12 values

Duplicate candidates: TF-IDF of `title + body` against the query, top 5, score rounded to 4 decimals. If the best score is >= 0.35, set `priors["duplicate"]` to `min(0.9, best_score)` instead of 0.05.

Signals are written to `audit_events.kind = "signals"` and `cases.last_signals_json`. They are inputs to the model. No function in `signals.py` returns a final type.

The scenario 3 sentence `The system is not allowing agents to call customers after 7 PM. Please fix this.` matches `CONFIG_RE` (`after 7 PM`) and does not match `BUG_RE`. The prior for config_ops is therefore higher than bug. The first classification is still type `bug` (doc 04). That split is required: the hint leans config, the decision leans bug until config and the rule are read.

## Question selection

```python
REQUIRED = {
    "bug": ["expected_behavior", "actual_behavior", "scope_who"],
    "feature": ["business_problem", "affected_users", "success_metric"],
    "enhancement": ["business_problem", "affected_users", "success_metric"],
    "config_ops": ["module", "exact_constraint"],
    "duplicate": [],
}
PRIORITY = [
    "success_metric", "exact_constraint", "expected_behavior", "actual_behavior",
    "business_problem", "affected_users", "scope_who", "module",
]
MARGIN = 0.15

def select_slot(scores: dict[str, float], facts: dict[str, dict], asked: list[str]) -> str | None:
```

`facts[key]` is `{"value", "status"}`. A slot is filled when value is non-empty and status is not `contradicted`. Never return a filled slot. Never return a slot in `asked`.

Take the leader and the runner-up by score. A slot is a candidate only if it is not filled and not in `asked`. If the runner-up is within `MARGIN` of the leader, walk `PRIORITY` and return the first candidate that is required by exactly one of those two types. If that finds nothing, or the runner-up is not within `MARGIN`, walk `PRIORITY` and return the first candidate that is required by the leader. If the leader has no such slot, return None.

This order is why scenario 2 asks `success_metric` first (feature leads, and that slot is the first feature slot in `PRIORITY`) and scenario 1 asks `expected_behavior` (first bug slot in `PRIORITY`). When bug and config_ops are within 0.15, `exact_constraint` wins because it is the first discriminating slot in `PRIORITY`.

`scores` passed by the loop are the latest classification `alternatives` when present, otherwise signal priors.

## Fact merge

```python
def merge_facts(session, case_id: str, extracted: list[dict], source: str) -> list[str]:
    """extracted items: key, value, confidence, status.
    Returns keys that contradicted a confirmed fact.
    """
```

If the key has a confirmed value and the new value is different after `strip().lower()`, do not update the confirmed row. Insert a `contradicted` row with the new value. The next intake question is a challenge, not `select_slot`.

Challenge text is produced by purpose `phrase_question` with observation field `challenge: {slot, old, new}`. The mock returns: `This contradicts a recorded fact ({slot} = {old}). The new statement says {new}. Which one should I keep, and what evidence supports it?`

## Extractor contract

LLM purpose `extract_facts` returns:

```json
{"facts": [{"key": "actual_behavior", "value": "...", "confidence": 0.8, "status": "confirmed"}]}
```

Allowed status values from the model are `confirmed` and `assumed` only. The loop sets `contradicted`.

`MockLLM.extract_facts(text)` rules (apply all that match):

| if text contains | fact |
| --- | --- |
| `dashboard` | module `dashboard` confirmed 0.9 |
| `dialer` | module `dialer` confirmed 0.9 |
| `1650` | expected_behavior `total collected 1650.00` confirmed 0.95 |
| `2800` | actual_behavior `dashboard shows 2800.00` confirmed 0.95 |
| `all loans` | scope_who `all loans` confirmed 0.9 |
| `collection calling agents` or `collection agents` | affected_users and, if bug slots are the open need, scope_who `collection agents` confirmed 0.9 |
| `ptp` | success_metric the sentence that contains `PTP` or `ptp`, confirmed 0.9 |
| `Success is` | success_metric = the clause after that phrase up to the next period, confirmed 0.9, unless a `ptp` fact was already set |
| `dialer limit` | exact_constraint `dialer calling limit` confirmed 0.85 |
| `business problem is` | business_problem = the clause after that phrase up to the next period, confirmed 0.9 |
| `exact constraint is` | exact_constraint = the clause after that phrase up to the next period, confirmed 0.9 |
| regex `after 7 PM` and the word `blocks` | exact_constraint `calls blocked after 7 PM` confirmed 0.8; actual_behavior `dialer blocks calls after 7 PM` confirmed 0.8 |
| `I expected calls to connect after 7 PM` | expected_behavior that sentence, confirmed 0.9 |
| `ops analysts` | affected_users `ops analysts` confirmed 0.9 |
| `without rework` | success_metric `weekly CSV used without rework` confirmed 0.85 |
| `2026-03-15` and `16 March` or `16 March` in the scenario 5 text | expected_behavior `India business date 2026-03-16` and actual_behavior `system showed 2026-03-15` confirmed 0.95; scope_who `that payment`; module `reports` |
| `west-coast` | business_impact `west-coast customers` assumed 0.6 |

Scenario 5 opening text already fills the bug slots, so the stop rule can fire without a question.

## Stop rule

```python
def stop_intake(confidence: float, type_: str, facts: dict, questions_asked: int) -> bool:
    if questions_asked >= 5:
        return True
    if confidence >= 0.75 and required_filled(type_, facts):
        return True
    return False
```

When stopping with gaps, insert an `assumed` fact for each missing required slot, value `unspecified`, confidence 0.2, source `stop_rule`, and append the key to `case.assumptions_json`.

Question audit: `kind=question`, output JSON `{"slot": "...", "redundant": false}`. `redundant` is true only if the slot was already filled. The selector must make that count stay 0. Evals read this field.

Asking is allowed only when status is `gathering`, `reopened`, or `classified`. Later statuses update facts and reclassify but do not ask intake questions.

## Classification schema

Purpose `classify` returns only:

```json
{
  "type": "bug",
  "confidence": 0.62,
  "rationale": "string",
  "evidence_refs": ["msg_abc"],
  "alternatives": {
    "bug": 0.62,
    "feature": 0.1,
    "enhancement": 0.05,
    "config_ops": 0.55,
    "duplicate": 0.04
  },
  "would_change_if": "string"
}
```

`validate_classification` rejects unknown types, confidence outside 0..1, missing `would_change_if`, and alternatives that omit a type. On a second parse failure, store type `bug`, confidence 0.3, rationale `fallback after malformed classification`, source `model`, and do not treat it as a stop.

Re-run classify after fact merge and after every tool result except `ask_user`.

Evidence policy the prompt states and the mock follows: a retrieved business rule alone does not finalize `config_ops`. `read_config` must show the same constraint. Docs can be stale.

Human override `POST /api/cases/{id}/classifications` body `{"type", "reason", "pattern"}`. Role `pm` or `admin`. Insert a classification with `source=human`, supersede the previous row, insert a `correction` knowledge item (`pattern` defaults to the first user message, `wrong_decision` is the previous type, `right_decision` is the new type, `reason` is the body), and append `evals/cases/auto/regression_<correction_id>.yaml` (gitignored) with `origin: correction`, the `prior_correction` block, `input` equal to the pattern, and `true_classification`.

Patch rejection also writes a correction: pattern is the hypothesis, wrong decision `patch accepted`, right decision `patch rejected`, reason is the reviewer comment.

## PRD tags and conflicts

Every PRD field has `tag` `confirmed` or `assumption`. `draft_prd` must reject `locked: true` on an assumption.

On PRD approval, set `locked=true`, `approver`, and `approved_at` on decisions whose tag is `confirmed`. Leave assumptions unlocked.

Locked-decision detector, used before the tool loop:

```python
OPPOSITES = {
    "gross_separate": ("net collection", "subtracted inline", "no separate"),
    "net_inline": ("gross collection", "separate column"),
}
```

If the latest user text contains an opposite phrase for a locked decision on the case, insert a conflict with both statements and stakeholders (stakeholder_a is the decision approver name, stakeholder_b is the current user name), notify `pm`, write an assistant message that quotes both positions, and do not call `update_prd`. New PRD versions stay blocked while that conflict is `open`.

Tickets are created only after PRD status is `approved`. Each ticket requires acceptance criteria.

## Ownership scan

```python
def scan(session, *, now: datetime, stale_after_seconds: int) -> dict:
    """Returns {"notifications_created": int, "reopened": int, "confirmations": int}
    """
```

- Tickets in `open`, `in_progress`, or `blocked` with `updated_at` older than the cutoff: notification `follow_up` to `assignee_role`, and `progress` to `requester`, plus a system message.
- Approvals `pending` older than the cutoff: notification `approval_needed` to `required_role`.
- Cases in `gathering` whose latest message is `assistant` and older than the cutoff: notification `follow_up` to `requester`.

Do not send a second notification of the same kind for the same target in the same scan if an unread one already exists.

`POST /api/followups/tick` body `{"stale_after_seconds": 0}` calls `scan`. Role `pm`, `engineer`, or `admin`.

An asyncio task started in the FastAPI lifespan sleeps `FOLLOWUP_INTERVAL_SECONDS` (default 300) and calls `scan` with `FOLLOWUP_STALE_SECONDS` (default 86400). Tests set the interval to `999999` and call the endpoint instead.

When a ticket is patched to `done`:

- If `validation_check` is `dashboard_total` or `business_date`, run that reproduction. `verdict=mismatch` reopens the case (`reopened`) with the tool output as the reason, sets the ticket back to `open`, and notifies the requester. The planted sandbox stays unpatched, so a dashboard ticket marked done must reopen. That is the demo of the check.
- If `validation_check` is `manual`, set the ticket to `pending_confirmation` and notify the requester with kind `confirm_resolution`.
- `POST /api/tickets/{id}/confirm` body `{"accepted": bool}`. Requester or admin. `accepted: false` reopens. `accepted: true` sets the ticket `done` and, if no open tickets remain and the case is `in_progress`, sets the case `resolved`.

All of these writes have audit rows. Notifications are in-app only.

## Retrieval

```python
def retrieve(session, query: str, k: int = 5) -> dict:
    """Returns {"hits": [...], "corrections": [...], "conflicts": [...]}"""
```

Exclude rows with non-empty `superseded_by`. Exclude `kind=correction` from `hits`. Rank hits by TF-IDF score times `(1 + 0.05 * authority_rank)`, then `effective_date` descending. Return `k` hits.

`corrections`: correction rows whose `pattern` token overlap (intersection over pattern token count) is >= 0.5. These are few-shot examples in the observation, not silent decisions.

`conflicts`: pairs inside `hits` that point at each other through `contradicts_id` and share `authority_rank`. Include both hits. The note text is `Equal-authority conflict between {id_a} and {id_b}; not auto-resolved.`

Past `resolved_bug` hits are hypotheses the prompt tells the model to verify in code, not duplicate verdicts.

## Evals before and after

Doc 09. The runner reports accuracy on seed cases with correction fixtures withheld, then accuracy with those fixtures loaded. Scenario 3 must pass in both phases without the fixture: evidence, not a stored correction, flips it from a bug lean to `config_ops`.

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_signals.py backend/tests/test_questions.py backend/tests/test_knowledge.py -q
```

Expected: all passed.

## Commit message

```
feat(agent): add signals, retrieval, and question selection
```
