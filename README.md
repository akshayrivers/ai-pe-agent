# Casework

Autonomous product and engineering desk for a collections operation. A requester describes a problem in plain language. The agent gathers the missing facts, classifies the request, and either investigates a bug in the sandbox or drafts a PRD. Nothing in the sandbox is edited in place. A "pull request" is an in-app patch record with a diff, pytest output, and an approval.

## Setup

Python 3.12 and Node 24.

```bash
cd /path/to/ai-pe-agent
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env
```

Leave `LLM_MODE=mock` to run with no API key. The scripted mock covers the five assignment scenarios offline.

```bash
PYTHONPATH=backend .venv/bin/python -m pytest -q
PYTHONPATH=backend:. .venv/bin/python -m evals.run
PYTHONPATH=backend .venv/bin/uvicorn app.main:app --reload --port 8000
```

Open http://127.0.0.1:8000 after the frontend has been built (`npm ci && npm run build` inside `frontend/`). Until `frontend/dist` exists, `GET /` returns `frontend not built` and the API still works.

Demo users, sent as `X-User-Token`:

| Name | Role | Token |
| --- | --- | --- |
| Riya Sen | requester | `requester-token` |
| Arun Mehta | pm | `pm-token` |
| Dev Shah | engineer | `engineer-token` |
| Noor Khan | admin | `admin-token` |

For a live model, set `LLM_MODE=live` and `LLM_API_KEY`. Live calls use Groq `openai/gpt-oss-20b` for tool steps and for `LLM_FAST_MODEL` (extraction, questions, classification). `openai/gpt-oss-120b` is available but a normal tool prompt did not return within 75 seconds, so it is not the default. `llama-3.3-70b-versatile` returns model_not_found on current Groq accounts. If the primary provider fails, the client retries and then calls `LLM_FALLBACK_*` (Gemini's OpenAI-compatible endpoint).

## Sandbox

`sandbox/` is a small collections package with planted defects. `pytest` at the repo root runs `backend/tests` and `sandbox/tests/locking` only. The spec tests in `sandbox/tests/spec` fail on the planted code and pass only inside the temp copy the agent patches. Do not "fix" the sandbox to make those spec tests pass.

## Evals

`python -m evals.run` writes `evals/results.md`. Accuracy before corrections is lower than after, because one case follows the word "add" until a human correction is retrieved.

## Render

There is no Render CLI in this environment. Deploy from the dashboard:

1. Push `main` to GitHub `akshayrivers/ai-pe-agent`.
2. In Render: New, Blueprint, connect that repo. Render reads `render.yaml`.
3. Leave `LLM_MODE=mock` for a demo with no key. For a live model, set `LLM_MODE=live` and paste `LLM_API_KEY`. Defaults are `LLM_MODEL=openai/gpt-oss-20b` and `LLM_FAST_MODEL=openai/gpt-oss-20b`. The fallback key is optional.
4. Deploy. `GET /api/health` returns `{"ok": true}`. In the UI, choose Riya Sen. The role switcher sends `requester-token`.
5. Free instances sleep. The first request after idle can take about a minute. SQLite lives on the instance disk and is wiped on a new deploy.

The process listens on Render's `PORT`, or 8000 when `PORT` is unset. It runs as non-root user `app` and seeds the app database and the sandbox database on boot.

Local image check:

```bash
docker build -t ai-pe-agent .
docker run --rm -d --name ai-pe-agent-smoke -p 8000:8000 ai-pe-agent
curl -fsS http://127.0.0.1:8000/api/health
docker stop ai-pe-agent-smoke
```

## Where to read next

- `docs/architecture.md` for the loop, intake, and guards
- `docs/decision-log.md` for what was rejected
- `docs/known-limitations.md` for what this build does not do
- `docs/plan/` for the step-by-step build notes
