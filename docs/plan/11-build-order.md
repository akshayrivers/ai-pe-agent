# 11 - Build order

## Goal

The execution checklist. Each step ends in one commit on `main`. Do not squash. Do not amend except to strip an AI `Co-authored-by` trailer that the environment appended.

## Inputs

All previous docs in this folder, plus doc 12.

## Checklist

1. `git init -b main` in `/Users/vinodakshat/Desktop/ai-pe-agent`. Add `.gitignore` from the implementation (venv, env, db, node_modules, dist, auto eval yaml). Commit `chore: initialize repository`.
2. Write `docs/plan/00` through `12` and `docs/decision-log.md`. Commit `docs: add actionable build plan and decision log`.
3. Sandbox package, seed, logs, config, locking tests, spec tests. Commit `feat(sandbox): plant collections defects, config, and logs`. Done-criteria: doc 05.
4. `backend/app` config, db, models, seed, rbac, llm client with retry, fallback, and JSON repair, audit helper. Unit tests for repair and for RBAC role checks that do not need the full loop. Commit `feat(backend): add persistence, llm client, audit, and rbac`.
5. `signals.py`, `questions.py`, `knowledge.py`, their tests. Commit `feat(agent): add signals, retrieval, and question selection`.
6. Loop, tools, mock policy, scenario tests. Commit `feat(agent): add guarded tool loop and scripted mock llm`.
7. Routes, follow-ups, API tests. Commit `feat(api): add case, approval, ticket, and follow-up routes`.
8. Frontend and a production build. Commit `feat(frontend): add casework review console`. The `dist/` folder stays gitignored.
9. Eval cases, runner, generated `evals/results.md`. Commit `test(evals): add scenario cases and results report`.
10. Dockerfile, render.yaml, `.env.example`. Local docker smoke. Commit `chore(deploy): add Dockerfile and render.yaml`.
11. `README.md`, `docs/architecture.md`, `docs/known-limitations.md`, and a short "What shipped" section at the bottom of `docs/decision-log.md`. Commit `docs: add setup, architecture, and known limitations`.

Push `main` to `akshayrivers/ai-pe-agent` (private) after step 2 and after each later step if the network is available. Create the GitHub repo with `gh repo create akshayrivers/ai-pe-agent --private --source=. --remote=origin --push`.

Before every push:

```bash
git log -1 --format=%B
```

The body must not contain `Co-authored-by`.

## Tests before each code commit

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend .venv/bin/python -m pytest -q
```

`pytest.ini` must not collect `sandbox/tests/spec`. Those tests fail until a temp copy is patched. That failure is the point.

## Done-criteria

```bash
git -C /Users/vinodakshat/Desktop/ai-pe-agent log --oneline
```

Expected: the commit subjects above, in order, and `git status` clean except for gitignored build artifacts.

## Commit message

This file is part of `docs: add actionable build plan and decision log`.
