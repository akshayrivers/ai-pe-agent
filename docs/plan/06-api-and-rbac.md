# 06 - API and RBAC

## Goal

HTTP surface for the UI, tests, and the follow-up demo. All paths are under `/api`.

## Inputs

- Docs 03, 04, and 12.
- Auth header: `X-User-Token`. Missing or unknown token: 401 `{"detail": "unauthorized"}`.
- Wrong role: 403 `{"detail": "forbidden"}`.

## Role matrix

| action | requester | pm | engineer | admin |
| --- | --- | --- | --- | --- |
| create case, post message, read own case | yes | yes | yes | yes |
| read any case | no | yes | yes | yes |
| decide patch approval | no | no | yes | yes |
| decide prd approval | no | yes | no | yes |
| decide rule_change approval | no | no | no | yes |
| patch ticket status | no | yes | yes | yes |
| confirm ticket | yes, if requester of the case | no | no | yes |
| followups tick | no | yes | yes | yes |
| override classification | no | yes | no | yes |
| read audit and metrics | own case only | yes | yes | yes |
| post feedback | yes | yes | yes | yes |

A requester who is not `cases.requester_id` cannot read that case.

## Endpoints

### GET /api/health

`{"ok": true}`. No auth.

### GET /api/whoami

Auth. `{"id", "name", "role"}`.

### POST /api/cases

Auth. Body `{"message": str}`. Title is the first 80 characters. `requester_id` is the caller. Runs `handle_user_message` on that message. Returns the case bundle (below). 201.

### GET /api/cases

Auth. List `{id, title, status, updated_at, requester_id}` visible to the caller, newest first.

### GET /api/cases/{id}

Auth and visibility. Bundle:

```json
{
  "case": {},
  "messages": [],
  "facts": [],
  "classifications": [],
  "latest_classification": {},
  "prds": [{"prd": {}, "versions": [], "decisions": []}],
  "conflicts": [],
  "patches": [],
  "pr_records": [],
  "approvals": [],
  "tickets": []
}
```

Datetimes as ISO strings. The bundle also includes `signals`, the parsed object from `case.last_signals_json`. Classification rows include parsed `evidence_refs` and `alternatives` in addition to the stored JSON strings. Each PRD version includes parsed `content` in addition to `content_json`. Patches include `function_name` plus `new_snippet` (the replacement function, or the whole file when `function_name` is `__file__`) so a later test run can reapply the change to a temp copy. `diff_text` is the unified diff.

### POST /api/cases/{id}/messages

Auth and visibility. Body `{"content": str}`. Runs the loop. Returns the bundle.

### GET /api/approvals?status=pending

Auth. `pm`, `engineer`, `admin`. Filter to kinds that role may decide (`admin` sees all).

### POST /api/approvals/{id}/decide

Body `{"decision": "approved"|"rejected", "comment": str}`. Apply the role matrix. On PRD approve: lock confirmed decisions, PRD status `approved`, case `in_progress`, notify requester. On PRD reject: PRD `rejected`, case `drafting_prd`. On patch approve: patch and PR record `approved`, case `in_progress`. On patch reject: statuses `rejected`, case `investigating`, write a correction knowledge item. On rule_change approve or reject: set the approval row only and notify the requester; do not edit `sandbox/config.yaml`.

### GET /api/tickets

Auth. `pm`, `engineer`, `admin` see all. Requester sees tickets for their cases.

### PATCH /api/tickets/{id}

Body `{"status", "blocker"}`. Allowed roles above except requester. Setting `done` runs the doc 12 re-check.

### POST /api/tickets/{id}/confirm

Body `{"accepted": bool}`. Doc 12.

### GET /api/audit?case_id=

Auth. Requester only if they own the case.

### GET /api/metrics

Auth. `pm`, `engineer`, `admin`.

```json
{
  "cases_total": 0,
  "by_status": {},
  "llm_calls": 0,
  "tokens_in": 0,
  "tokens_out": 0,
  "cost_usd": 0.0,
  "avg_latency_ms": 0,
  "tool_calls": 0,
  "approvals_pending": 0
}
```

`cost_usd` is the sum of projected costs.

### GET /api/faults and POST /api/faults

Auth. `admin` only. The body is `{"mode", "tool_name", "remaining"}`.

`mode` is `off`, `force_test_failure`, `llm_malformed`, `tool_error`, or `provider_down`. `tool_error` requires `tool_name`. `llm_malformed` corrupts the next `remaining` model responses, then turns itself off. `force_test_failure` makes `run_tests` report failure after pytest runs. `provider_down` skips the primary provider and uses the fallback.

Each fired fault is an audit row with `kind=fault` and a system message on the case. Setting the control also writes an audit row with an empty `case_id`.

### POST /api/cases/{id}/feedback

Body `{"rating": int, "comment": str, "correction": str}`. If `correction` is non-empty, create a correction knowledge item and an auto eval file as in doc 12.

### POST /api/cases/{id}/classifications

Doc 12 override.

### GET /api/notifications

Auth. Rows where `role` equals the caller role or `user_id` equals the caller id. Newest first.

### POST /api/notifications/{id}/read

Auth, only if the notification is visible. Sets `read=true`.

### POST /api/followups/tick

Body `{"stale_after_seconds": 0}`. Doc 12.

### GET /api/knowledge?q=

Auth. `pm`, `engineer`, `admin`. Returns `retrieve` for `q`.

## Static files

If `frontend/dist/index.html` exists, serve it for `GET /` and serve other built assets. Do not let the static mount swallow `/api`. If the dist folder is missing, `GET /` returns 200 text `frontend not built`. Tests must pass without a frontend build.

## Files

- `backend/app/main.py`
- `backend/app/rbac.py`
- `backend/app/routes/cases.py`
- `backend/app/routes/approvals.py`
- `backend/app/routes/tickets.py`
- `backend/app/routes/meta.py`
- `backend/app/serialize.py`

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_rbac.py backend/tests/test_api.py -q
```

Expected: all passed.

## Commit message

```
feat(api): add case, approval, ticket, and follow-up routes
```
