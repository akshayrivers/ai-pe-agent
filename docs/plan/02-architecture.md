# 02 - Architecture

## Goal

Describe the running system so implementation does not add a second agent framework, a second database, or a hardcoded scenario script in the request path.

## Inputs

- Doc 01 and doc 12.

## Components

```
React UI (static files)
    -> FastAPI routes + RBAC
        -> handle_user_message (loop.py)
            -> signals.analyze (pure, audited)
            -> knowledge.retrieve (audited)
            -> LLM extract_facts / phrase_question / classify / tool_step
            -> ToolRegistry (one tool per model step)
                -> SQLite app db
                -> sandbox code, sqlite, logs, config (read-only)
                -> temp copy of sandbox for pytest
            -> audit_events
        -> followups scan (asyncio task + POST /api/followups/tick)
```

There is one agent loop. It is not a graph library and not a per-scenario Python script in production code. `MockLLM` is scripted so tests and the offline demo are deterministic. The live client sends the same observation text the mock sees.

## Why a single loop

The assignment forbids a predefined questionnaire and a hardcoded workflow. The model chooses the next tool. Code rejects illegal choices: unknown tools, illegal status transitions, patches before reproduction, a third patch, tickets before PRD approval, config_ops code patches, and approvals by the wrong role.

Intake is the exception that is intentionally code-shaped: slot choice and the stop rule are deterministic. The model still writes the fact values, the question wording, and the classification.

## Data flow for one user message

1. Persist the user message.
2. Run `signals.analyze` on the concatenated user text plus the knowledge and open-case corpus. Persist the JSON on the case and in `audit_events`.
3. `knowledge.retrieve` the latest user text. Pass hits, equal-authority conflicts, and matching corrections into the observation.
4. LLM purpose `extract_facts`. Merge into `case_facts`. Never overwrite a `confirmed` fact with a different value; mark the new claim contradicted and challenge it.
5. LLM purpose `classify`. Validate the schema. Insert a new `classifications` row and set `superseded_by` on the previous row.
6. If a locked decision's opposite phrase is in the new message, write a conflict, notify `pm`, and stop this turn.
7. If status is `gathering`, `reopened`, or `classified`, and the stop rule is false, and fewer than 5 questions were asked: `questions.select_slot` picks one empty slot; LLM purpose `phrase_question` writes the text; stop the turn.
8. Otherwise record missing required slots as `assumed` facts, move `gathering` to `classified` when that transition is legal, and enter the tool loop.
9. Tool loop, at most 12 steps this turn and 30 steps on the case: one LLM tool call, validate, execute, audit, reclassify, repeat until `ask_user`, a terminal tool, or the budget.

## Case status

`gathering -> classified -> investigating | drafting_prd -> awaiting_approval -> in_progress -> resolved | escalated | reopened`

Legal edges are listed in doc 04. The model does not set status by writing a string. Tools request a transition and `state.transition` accepts or returns an error.

## Trade-offs

- SQLite is one file, easy to ship on Render's free disk, and wrong for multi-instance writes. One web instance only.
- TF-IDF will miss paraphrases a vector index might catch. It is inspectable and has no extra service.
- MockLLM encodes the five scenarios plus a generic policy. That proves the guardrails. It is not evidence about a hosted model. Live mode is the same loop with `LLM_MODE=live`.
- Reclassifying after every tool spends extra tokens. The assignment asked for that, and every call is audited.

## Files

Doc 03 and the repo layout in the approved plan. Do not create `backend/app/agent/graph.py` or a LangChain dependency.

## Done-criteria

```bash
test -f docs/plan/02-architecture.md && echo OK
```

Expected output: `OK`

## Commit message

Included in `docs: add actionable build plan and decision log`.
