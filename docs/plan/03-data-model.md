# 03 - Data model

## Goal

Create every SQLite table in `backend/app/models.py` with SQLModel. Names and fields below are final.

## Inputs

- Doc 12 (fact slots, classification schema, knowledge fields, PRD decisions).
- Database file: `DATABASE_URL`, default `sqlite:///./data/app.db` relative to the process working directory (the repo root).

## Conventions

- Primary keys are strings from `new_id(prefix)` in `backend/app/ids.py`: `uuid4().hex[:12]` prefixed, for example `case_a1b2c3d4e5f6`.
- Timestamps are naive UTC `datetime` via `utcnow()` in `backend/app/timeutil.py` (`datetime.now(timezone.utc).replace(tzinfo=None)`).
- JSON values are `str` columns written with `json.dumps`. Do not use a JSON column type.
- `Session(engine, expire_on_commit=False)`.

## Tables

### users

| column | type | notes |
| --- | --- | --- |
| id | str pk | |
| name | str | |
| email | str | |
| role | str | `requester`, `pm`, `engineer`, `admin` |
| token | str unique | demo credential, sent as `X-User-Token` |

Seed exactly these users in `backend/app/seed.py`:

| id | name | role | token |
| --- | --- | --- | --- |
| u_req | Riya Sen | requester | requester-token |
| u_pm | Arun Mehta | pm | pm-token |
| u_eng | Dev Shah | engineer | engineer-token |
| u_admin | Noor Khan | admin | admin-token |

### cases

| column | type | notes |
| --- | --- | --- |
| id | str pk | |
| title | str | first 80 chars of the opening message |
| status | str | default `gathering` |
| requester_id | str | users.id |
| summary | str | rebuilt from facts, classification, conflicts; cap 4000 chars |
| step_count | int | default 0, max 30 |
| questions_asked | int | default 0, cap 5 |
| asked_slots_json | str | JSON list of slot keys already asked |
| last_signals_json | str | last `signals.analyze` result |
| assumptions_json | str | JSON list of slot keys assumed at stop |
| resolution | str | final or escalation packet text |
| created_at | datetime | |
| updated_at | datetime | |

### messages

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `msg` |
| case_id | str | index |
| author_role | str | `user`, `assistant`, `system` |
| author_user_id | str or empty | |
| content | str | |
| created_at | datetime | |

### case_facts

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `fact` |
| case_id | str | index |
| key | str | slot name |
| value | str | |
| source | str | message id or audit/tool id |
| confidence | float | 0 to 1 |
| status | str | `confirmed`, `assumed`, `contradicted` |
| created_at | datetime | |
| updated_at | datetime | |

One active row per `(case_id, key)` where status is not `contradicted`. A contradicting claim inserts a new row with status `contradicted` and does not delete the confirmed row.

Slot keys the extractor may fill:

`module`, `symptom`, `expected_behavior`, `actual_behavior`, `scope_who`, `scope_count`, `started_when`, `frequency`, `recent_changes`, `business_impact`, `stated_solution_vs_problem`, `business_problem`, `affected_users`, `success_metric`, `exact_constraint`

Required sets (a slot counts as filled when a row exists, status is not `contradicted`, and value is non-empty):

- `bug`: `expected_behavior`, `actual_behavior`, `scope_who`
- `feature` and `enhancement`: `business_problem`, `affected_users`, `success_metric`
- `config_ops`: `module`, `exact_constraint`
- `duplicate`: none

### classifications

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `clf` |
| case_id | str | index |
| version | int | 1-based per case |
| type | str | `bug`, `feature`, `enhancement`, `config_ops`, `duplicate` |
| confidence | float | |
| rationale | str | |
| evidence_refs_json | str | JSON list of strings |
| alternatives_json | str | JSON object of type to score |
| would_change_if | str | |
| source | str | `model` or `human` |
| superseded_by | str or empty | id of the newer row |
| created_at | datetime | |

The current classification is the row with empty `superseded_by`.

### tickets

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `tix` |
| case_id | str | |
| title | str | |
| description | str | |
| acceptance_criteria | str | required, non-empty |
| status | str | `open`, `in_progress`, `blocked`, `pending_confirmation`, `done` |
| assignee_role | str | |
| blocker | str | |
| depends_on | str | ticket id or empty |
| validation_check | str | `dashboard_total`, `business_date`, or `manual` |
| created_at | datetime | |
| updated_at | datetime | |

### prds

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `prd` |
| case_id | str | |
| title | str | |
| current_version | int | |
| status | str | `draft`, `pending_approval`, `approved`, `rejected` |
| created_at | datetime | |

### prd_versions

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `prdv` |
| prd_id | str | |
| version | int | |
| content_json | str | snapshot, schema below |
| created_at | datetime | |

`content_json` object:

```json
{
  "problem": {"value": "", "tag": "confirmed"},
  "users": {"value": "", "tag": "confirmed"},
  "baseline": {"value": "", "tag": "assumption"},
  "goals_metrics": {"value": "", "tag": "confirmed"},
  "proposed_solution": {"value": "", "tag": "assumption"},
  "alternatives": {"value": "", "tag": "assumption"},
  "non_goals": {"value": "", "tag": "confirmed"},
  "edge_cases": {"value": "", "tag": "assumption"},
  "open_questions": {"value": "", "tag": "confirmed"},
  "dependencies": {"value": "", "tag": "assumption"},
  "acceptance_criteria": {"value": "", "tag": "confirmed"}
}
```

`tag` is `confirmed` or `assumption` only.

### decisions

Source of truth for locks. The version snapshot copies them into `content_json` under `decisions` as a list, but updates go through this table.

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `dec` |
| case_id | str | |
| prd_id | str | |
| key | str | stable key, e.g. `export_basis` |
| statement | str | |
| value | str | machine value, e.g. `gross_separate` |
| tag | str | `confirmed` or `assumption` |
| locked | bool | default false |
| approver | str | user id or empty |
| approved_at | datetime or null | |
| introduced_in_version | int | |
| created_at | datetime | |

An assumption cannot be stored with `locked=true`. Reject that write.

### conflicts

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `conf` |
| case_id | str | |
| topic | str | |
| decision_id | str | |
| position_a | str | |
| stakeholder_a | str | |
| position_b | str | |
| stakeholder_b | str | |
| status | str | `open` or `resolved` |
| resolution | str | |
| created_at | datetime | |

### approvals

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `apr` |
| case_id | str | |
| kind | str | `patch`, `prd`, `rule_change` |
| target_id | str | pr record id, prd id, or case id |
| status | str | `pending`, `approved`, `rejected` |
| required_role | str | `engineer` for patch, `pm` for prd, `admin` for rule_change |
| summary | str | |
| requested_by | str | user id |
| decided_by | str | |
| comment | str | |
| created_at | datetime | |
| decided_at | datetime or null | |

`admin` may decide any kind. `engineer` may not decide `prd` or `rule_change`. `pm` may not decide `patch` or `rule_change`.

### patches

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `pat` |
| case_id | str | |
| attempt | int | 1-based |
| hypothesis | str | |
| relative_path | str | |
| diff_text | str | unified diff |
| test_output | str | |
| test_passed | bool | |
| status | str | `proposed`, `tests_failed`, `tests_passed`, `approved`, `rejected` |
| created_at | datetime | |

### pr_records

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `pr` |
| case_id | str | |
| patch_id | str | |
| summary | str | |
| diff_text | str | copy |
| test_output | str | copy |
| test_passed | bool | |
| status | str | `open`, `approved`, `rejected` |
| created_at | datetime | |

### knowledge_items

| column | type | notes |
| --- | --- | --- |
| id | str pk | |
| kind | str | `resolved_bug`, `prd`, `doc`, `business_rule`, `correction` |
| title | str | |
| body | str | |
| pattern | str | corrections: overlap pattern |
| wrong_decision | str | |
| right_decision | str | |
| reason | str | |
| version | int | default 1 |
| effective_date | str | `YYYY-MM-DD` |
| owner | str | |
| authority_rank | int | business_rule 40, correction 30, doc 20, prd 10, resolved_bug 10 |
| contradicts_id | str | other knowledge id or empty |
| source_case_id | str | |
| superseded_by | str | |
| created_at | datetime | |
| updated_at | datetime | |

Authority used for sorting is that integer. Corrections are also returned in a separate few-shot list (doc 12). Ranking order remains business rule above correction above doc above prd and past bugs.

### feedback

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `fb` |
| case_id | str | |
| user_id | str | |
| rating | int | 1 to 5 |
| comment | str | |
| correction | str | free text; if non-empty, also create a `correction` knowledge item |
| created_at | datetime | |

### notifications

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `ntf` |
| role | str | inbox role |
| user_id | str | optional specific user |
| case_id | str | |
| kind | str | `follow_up`, `progress`, `confirm_resolution`, `approval_needed` |
| message | str | |
| read | bool | default false |
| created_at | datetime | |

### audit_events

| column | type | notes |
| --- | --- | --- |
| id | str pk | prefix `aud` |
| case_id | str | index, empty if global |
| kind | str | `llm_call`, `tool_call`, `signals`, `knowledge_retrieve`, `transition`, `error`, `question` |
| actor | str | user id or `agent` or `system` |
| tool_name | str | tool or LLM purpose |
| input_json | str | |
| output_json | str | |
| tokens_in | int | |
| tokens_out | int | |
| latency_ms | int | |
| cost_usd | float | projected at `llama-3.3-70b-versatile` rates even for mock (see doc 12) |
| created_at | datetime | |

## Engine helpers

`backend/app/db.py`:

```python
def reset_engine() -> None: ...
def get_engine(): ...
def init_db() -> None: ...
def session_scope(): ...
```

`init_db` creates tables, calls `seed.seed_if_empty(session)`, and calls `sandbox_db.ensure_sandbox_db()`.

## Done-criteria

After implementation (not this docs commit):

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend .venv/bin/python -c "from app.db import init_db, reset_engine; reset_engine(); init_db(); print('DB_OK')"
```

Expected output includes `DB_OK`.

## Commit message

Models ship in `feat(backend): add persistence, llm client, audit, and rbac`.
This document ships in `docs: add actionable build plan and decision log`.
