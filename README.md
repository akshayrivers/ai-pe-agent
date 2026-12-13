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


## Demo preview

A recorded live walkthrough of the five scenarios, fault injection, audit tokens, and a human override is in [`docs/demo/`](docs/demo/). Video is about 7 minutes:

https://github.com/akshayrivers/ai-pe-agent/blob/main/docs/demo/casework-demo.mp4

<video src="docs/demo/casework-demo.mp4" controls width="720"></video>

| Dashboard bug | Patch approval | Feature PRD |
| --- | --- | --- |
| ![gathering](docs/demo/screenshots/01-scenario1-gathering.png) | ![patch approval](docs/demo/screenshots/03-scenario1-patch-approval.png) | ![PRD](docs/demo/screenshots/07-scenario2-prd-fields.png) |

| Decision locked | Fault escalation | Human override |
| --- | --- | --- |
| ![locked decision](docs/demo/screenshots/14-scenario4-decision-locked.png) | ![DST escalation](docs/demo/screenshots/17-scenario5-fault-escalation.png) | ![override](docs/demo/screenshots/19-human-override.png) |

Full screenshot list, recording notes, and live-run deviations are in [`docs/demo/README.md`](docs/demo/README.md).

## Demo runbook

Start with `LLM_MODE=mock` if the free quotas are spent. Build the UI once (`npm ci && npm run build` in `frontend/`), then:

```bash
PYTHONPATH=backend .venv/bin/python -m uvicorn app.main:app --port 8000
```

Open http://127.0.0.1:8000. The role switcher is the user menu. Tokens are `requester-token`, `pm-token`, `engineer-token`, and `admin-token`.

Point at the audit timeline after each beat. Injected faults show up there as `fault` and as a system message in the case.

### 1. Dashboard numbers are wrong

Role: Riya Sen (requester). New case. Paste:

```
The collection dashboard is showing incorrect numbers.
```

The agent should ask what number you expected. Reply:

```
It is the total collected on the collections dashboard for as-of date 2026-03-31. I expected 1650.00. The dashboard shows 2800.00. This is for all loans, reported by finance today.
```

Point out: classification `bug`, the reproduce line 2800 versus 1650, the patch diff, a passing spec run, and an engineer approval. Switch to Dev Shah and approve the patch. The sandbox file on disk does not change.

### 2. Agent productivity

Stay as Riya. New case:

```
We need AI to improve agent productivity.
```

Answer the questions with PTP per agent per day, not more dials, then wrap-up as the problem and a 20 percent PTP goal. Point out: type `feature`, the SQL baseline (wrap-up about 750 seconds, PTP about 11), alternatives that mention wrap-up, and a PM approval. Switch to Arun Mehta. He can approve the PRD. Dev Shah cannot.

### 3. Calling window

As Riya:

```
The system is not allowing agents to call customers after 7 PM. Please fix this.
```

Reply that all collection agents are blocked after 7 PM, daytime calls work, and the limit should change for west-coast customers. Point out: the first label can lean bug or enhancement, then `read_config` shows 19:00 and the TRAI rule, and the stored type becomes `config_ops`. There is no code patch. Switch to Noor Khan and show the `rule_change` approval. Approving it does not edit `config.yaml`.

### 4. CSV export conflict

As Riya, one message is enough:

```
The business problem is that ops retypes dashboard totals every Monday. Affected users are ops analysts. Success metric is a weekly CSV used without rework. Please add a CSV download on the collection dashboard. It must show gross collections only, with reversals in a separate column. Ops confirmed this yesterday.
```

Switch to Arun and approve the PRD so the gross-separate decision locks. Switch back to Riya and send:

```
Finance requires net collections with reversals subtracted inline and no separate reversals column. Update the PRD.
```

Point out: one PRD version, an open conflict with both positions, and the locked decision still `gross_separate`.

### 5. Business date, including a failure

As Riya:

```
Payments posted after 6:30 PM UTC are landing on the wrong business date in the settlement report. A payment at 2026-03-15 19:00 UTC showed as 15 March but India business date should be 16 March.
```

In mock mode the agent tries plus five hours, then plus 5:30, both fail, and the case escalates. The spec also contains `test_dst_late_night_settlement_not_fixed_eastern_offset`: 2026-07-15 04:30 UTC is 15 July in New York (EDT, UTC-4). A fixed UTC-5 offset returns 14 July, so a plausible single-offset fix fails for real.

If a live model writes a correct `ZoneInfo` fix and the tests pass, switch to Noor Khan, open Metrics, set fault mode `force_test_failure`, and Apply. Rerun the case. `run_tests` still runs pytest, then reports that DST failure and the timeline shows the injected fault. Turn the fault off before the next scenario.

Other modes, same Metrics form: `llm_malformed` corrupts the next N responses so the JSON repair runs; `tool_error` raises a named tool; `provider_down` skips the primary provider and uses the fallback.

### Classification override

As Arun or Noor, open a case whose label you disagree with. In the inspector, Human override: set the type, give a reason, and a pattern such as `evening calling dialer limit`. Submit. The new classification is `source=human`, a correction is stored, and the next similar case can cite it. The evening opening for that demo is: "Please add evening calling for agents after 8 PM."

### Quotas

Groq's free tier resets daily per model (the cap that stopped `openai/gpt-oss-20b` was 200,000 tokens). Gemini's free tier is 500 requests per day for `gemini-3.5-flash-lite` and resets at midnight Pacific. Record the demo video after a reset. Until then use `LLM_MODE=mock`. `python -m evals.run --live` can take `--provider gemini`, `--model`, `--pace-seconds`, `--max-calls`, and `--max-turns`. A 429 or a spent budget writes the partial table and stops.

## Where to read next

- `docs/demo/` for the recorded walkthrough (video and screenshots)
- `docs/architecture.md` for the loop, intake, and guards
- `docs/decision-log.md` for what was rejected
- `docs/known-limitations.md` for what this build does not do
- `docs/plan/` for the step-by-step build notes
