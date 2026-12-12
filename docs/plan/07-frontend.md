# 07 - Frontend

## Goal

A single React + Vite + TypeScript app, built to static files, that a reviewer can click through without reading the database.

## Inputs

- Doc 06 for the JSON shapes and the four demo tokens.
- Product name: Casework.

## Files

```
frontend/package.json
frontend/tsconfig.json
frontend/vite.config.ts
frontend/index.html
frontend/src/main.tsx
frontend/src/api.ts
frontend/src/App.tsx
frontend/src/styles.css
```

Dependencies, and no others:

```json
{
  "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"},
  "devDependencies": {
    "@types/react": "^18.3.18",
    "@types/react-dom": "^18.3.5",
    "@vitejs/plugin-react": "^4.3.4",
    "typescript": "^5.7.2",
    "vite": "^6.0.6"
  }
}
```

`npm run build` must succeed. Vite dev server proxies `/api` to `http://127.0.0.1:8000`. The built app uses relative `/api`.

## Layout

No client-side router. A top bar and a view switcher: Cases, Approvals, Tickets, Audit, Notifications.

Top bar: wordmark "Casework", the current user name and role, a role switcher with the four seeded users (label is the name and role, value is the token), and the metrics cost and token totals when the role can read metrics.

Visual rules: background `#f3efe6`, ink `#1e1a14`, cards `#fffdf8`, line `#ddd6c8`, accent `#0c6b58`. System font stack. No purple gradient, no emoji, no stock illustration.

## Cases view

Three columns.

- Left: case list from `GET /api/cases`. Button "New request" focuses the composer. Five example prompts that fill the composer and send immediately. The prompt strings are exactly the opening lines in doc 08.
- Center: messages. User, assistant, and system are visually distinct. Composer posts `POST /api/cases` when none is selected and `POST /api/cases/{id}/messages` otherwise. Disable the composer while the request is in flight.
- Right inspector, stacked sections:
  - Classification: type, confidence, version, rationale, alternatives, `would_change_if`, evidence refs. If more than one classification exists, show the older versions collapsed under "Earlier versions".
  - Signals: priors and entities from `case.last_signals_json`.
  - Facts: key, value, status, confidence, source. Status `assumed` and `contradicted` use distinct labels.
  - PRD: each version's fields with their tag. Decisions show locked or unlocked, approver, timestamp.
  - Conflicts: both positions, stakeholders, status.
  - Patch: attempt, hypothesis, diff in a `<pre>`, test output, passed or failed. PR record status.
  - Approvals on this case with Approve and Reject buttons when `whoami.role` is allowed to decide that kind. Comment field required for reject (non-empty).

## Approvals view

`GET /api/approvals?status=pending`. Each row shows kind, case id, summary, required role, and the same decide buttons.

## Tickets view

Board columns Open, In progress, Blocked, Pending confirmation, Done. A control sets status. When status becomes done, refresh the case because a failed check reopens it. Pending confirmation shows Accept and Reject for the requester, calling `POST /api/tickets/{id}/confirm`.

## Audit view

Select a case, `GET /api/audit?case_id=`. Timeline rows: time, kind, tool or purpose, tokens, latency ms, projected cost, and a disclosure for input and output JSON.

## Notifications view

List from `GET /api/notifications`. Clicking marks it read and opens the case.

## Empty and error states

Show the response `detail` string on 401, 403, and 500. Empty lists say what is empty in one sentence.

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent/frontend
npm install
npm run build
test -f dist/index.html && echo UI_BUILT
```

Expected: build exit 0 and `UI_BUILT`.

Then, with the API running and `LLM_MODE=mock`, a manual pass (also done by the implementer with the browser tools):

1. As Riya Sen, send the scenario 1 opening line, answer with the doc 08 reply, and see type `bug`, a diff, and `tests_passed` true.
2. Switch to Dev Shah and approve the patch. The sandbox file on disk must still contain `total += amount + allocated`.
3. As Riya, run scenario 3 and see an earlier classification of `bug` and a later `config_ops`, plus a rule-change approval, and no patch.
4. Open Audit and see at least one `signals` row and one `llm_call` row with token counts.

## Commit message

```
feat(frontend): add casework review console
```
