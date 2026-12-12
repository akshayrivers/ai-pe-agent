# 10 - Deploy

## Goal

One Docker image that serves the API and the built UI. Render free web service via `render.yaml`. Do not log into Render from this machine. There is no Render CLI. Verify the image locally and write the click-steps into `README.md`.

## Inputs

- Docs 06 and 07. The image build runs `npm run build`.

## Dockerfile

Multi-stage.

1. `node:24-bookworm` as `webbuild`. Workdir `/src/frontend`. Copy `frontend/package.json` and `frontend/package-lock.json`. `npm ci`. Copy the rest of `frontend/`. `npm run build`.
2. `python:3.12-slim`. Workdir `/app`. Copy `backend/requirements.txt` and `pip install --no-cache-dir -r requirements.txt`. Copy `backend`, `sandbox`, `evals`, `docs`. Copy the dist from the web stage to `/app/frontend/dist`.
3. `ENV PYTHONPATH=/app/backend`, `LLM_MODE=mock`, `PYTHONUNBUFFERED=1`. `EXPOSE 8000`. Copy `/usr/share/zoneinfo` from the node stage so `zoneinfo` can resolve `Asia/Kolkata` inside `python:3.12-slim` without an apt install. Run as non-root user `app`. That user owns `/app/data`, `/app/sandbox/data`, and `/app/evals/cases/auto`.
4. `CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]`. Render sets `PORT`. A local run with no `PORT` stays on 8000. `exec` makes uvicorn pid 1.

The process working directory is `/app`, so the default sqlite file is `/app/data/app.db`. `init_db` creates the `data` directory.

Seed-on-boot: `init_db` inside the FastAPI lifespan, which also starts the follow-up task. `pytest` comes from `backend/requirements.txt`. The sandbox is `/app/sandbox` (`SANDBOX_ROOT`). `run_tests` copies that tree to a temp dir and runs `python -m pytest` there. `.dockerignore` keeps host `node_modules`, `.venv`, `.env`, and `*.db` out of the build context so the sandbox database is created from `seed.sql` on boot.

## render.yaml

```yaml
services:
  - type: web
    name: ai-pe-agent
    runtime: docker
    plan: free
    dockerfilePath: ./Dockerfile
    healthCheckPath: /api/health
    envVars:
      - key: LLM_MODE
        value: mock
      - key: LLM_BASE_URL
        value: https://api.groq.com/openai/v1
      - key: LLM_MODEL
        value: openai/gpt-oss-20b
      - key: LLM_FAST_MODEL
        value: openai/gpt-oss-20b
      - key: LLM_API_KEY
        sync: false
      - key: LLM_FALLBACK_BASE_URL
        value: https://generativelanguage.googleapis.com/v1beta/openai/
      - key: LLM_FALLBACK_MODEL
        value: gemini-2.0-flash
      - key: LLM_FALLBACK_API_KEY
        sync: false
      - key: FOLLOWUP_INTERVAL_SECONDS
        value: "300"
      - key: FOLLOWUP_STALE_SECONDS
        value: "86400"
```

`sync: false` means Render asks for the value in the dashboard and does not commit it.

## Local smoke

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
docker build -t ai-pe-agent .
docker run --rm -d --name ai-pe-agent-smoke -p 8000:8000 ai-pe-agent
sleep 3
curl -fsS http://127.0.0.1:8000/api/health
curl -fsS -X POST http://127.0.0.1:8000/api/cases \
  -H "X-User-Token: requester-token" \
  -H "Content-Type: application/json" \
  -d '{"message":"The collection dashboard is showing incorrect numbers."}'
docker stop ai-pe-agent-smoke
```

Expected: health JSON `{"ok":true}` and the case JSON contains an assistant message.

## Click-steps (copy into README)

1. Push `main` to GitHub `akshayrivers/ai-pe-agent`.
2. In the Render dashboard, New, Blueprint, connect the GitHub repo. Render reads `render.yaml`.
3. Leave `LLM_MODE=mock` to demo with no key. For a live model, set `LLM_MODE=live` and paste `LLM_API_KEY`. Optional fallback key for Gemini.
4. Deploy. Open the service URL. `GET /api/health` returns ok. Sign in by choosing Riya Sen in the role switcher (the UI sends `requester-token`).
5. Free instances sleep. The first request after idle can take about a minute. The sqlite file is on the instance disk and is wiped on a new deploy.

## Done-criteria

The docker smoke above exits 0.

## Commit message

```
chore(deploy): add Dockerfile and render.yaml
```
