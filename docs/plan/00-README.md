# 00 - How to use these docs

## Goal

Execute this repository one document at a time. A weaker model must be able to implement a document without inventing endpoints, table names, tool names, or state transitions.

## Execution order

1. `00-README.md` (this file)
2. `01-problem-and-scope.md`
3. `02-architecture.md`
4. `03-data-model.md`
5. `12-intake-classification-learning.md` (authority for intake, facts, classification, knowledge, follow-ups)
6. `04-agent-loop-and-tools.md` (authority for the tool loop; intake details defer to doc 12)
7. `05-sandbox-app.md`
8. `06-api-and-rbac.md`
9. `07-frontend.md`
10. `08-scenarios.md`
11. `09-evals.md`
12. `10-deploy.md`
13. `11-build-order.md` (the commit checklist)

Where doc 04 and doc 12 disagree, doc 12 wins for intake, classification, PRD fields, ownership, and knowledge. Where doc 04 and doc 12 disagree on tool names or patch rules, doc 04 wins only if doc 12 is silent.

## Golden rules

- Python 3.12, FastAPI, SQLModel, SQLite, React + Vite + TypeScript. One process serves the API and the built frontend.
- Dependencies are exactly `backend/requirements.txt` and `frontend/package.json`. Do not add packages.
- LLM access is an OpenAI-compatible client. Environment variables: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_MODEL`, `LLM_MODE` (`mock` or `live`). Default provider target is Groq `llama-3.3-70b-versatile`. Fallback target is Gemini's OpenAI-compatible endpoint. `MockLLM` must run tests, evals, and the demo with no network.
- Never commit secrets. Commit `.env.example` only.
- "PR" means an in-app patch record (unified diff, pytest output, approval state). Do not call the GitHub API.
- Apply patches only to a temporary copy of `sandbox/`. Never write the planted sandbox files.
- Signals, question-slot choice, stop rules, transition checks, RBAC, and the two-attempt patch cap are code. The LLM extracts facts, phrases the chosen question, classifies, and picks one tool per step.
- Commit as the existing git identity. Never add a `Co-authored-by` trailer for Cursor, an agent, or any AI. If one appears, remove it before push and verify with `git log -1 --format=%B`.
- Run the document's Done-criteria command and expect the documented output before committing. Use the document's commit message.
- No emojis in docs, UI copy, logs, or commit messages.

## Repo root

`/Users/vinodakshat/Desktop/ai-pe-agent`

Create it with `git init -b main`. Do not run git commands in `/Users/vinodakshat` (that directory is a different repository).

## Done-criteria

```bash
test -f docs/plan/00-README.md && echo OK
```

Expected output: `OK`

## Commit message

This file is part of the planning-docs commit. Do not commit it alone.

```
docs: add actionable build plan and decision log
```
