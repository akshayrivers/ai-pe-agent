# 01 - Problem and scope

## Goal

Restate the assignment and map every requirement to a feature in this repo or to a documented limitation.

## Inputs

- Assignment: Autonomous AI Product & Engineering Agent (vague ops requests become investigated bugs or PRDs, with memory, RBAC, audit, evals).
- Locked stack and the intake amendment in `12-intake-classification-learning.md`.

## In scope for this build

| Requirement | Where it lives |
| --- | --- |
| Natural-language intake, memory, no fixed questionnaire | `backend/app/agent/loop.py`, `questions.py`, case messages and facts |
| Deterministic hints (keywords, entities, TF-IDF duplicates) | `backend/app/agent/signals.py` |
| LLM fact extraction into slotted facts with source and status | `case_facts`, LLM purpose `extract_facts` |
| Code chooses the next missing discriminating slot; LLM only phrases it | `questions.py` |
| Stop at confidence >= 0.75 and required slots, or at 5 questions | `intake.py` |
| Classification versioned, with alternatives and `would_change_if` | `classifications` table |
| Reclassify after new facts and after tool results | `loop.py` |
| Bug path: expected vs actual, independent reproduction, logs, code, temp patch, tests, PR record | tools in `04-agent-loop-and-tools.md` |
| Two failed patches, then escalation with a full packet | `policy_rules.py`, `escalate` |
| PRD with confirmed vs assumption fields; assumptions cannot be locked | `draft_prd`, `decisions` |
| Locked-decision contradiction becomes a conflict; old PRD versions stay | `record_conflict`, `update_prd` |
| Tickets only after PRD approval, each with acceptance criteria | `create_tickets` |
| Follow-ups on a timer and via `POST /api/followups/tick` | `backend/app/followups.py` |
| Ticket done re-checks the original check and asks the requester | `followups.py` |
| Knowledge retrieval, corrections as few-shot, auto eval case | `knowledge.py` |
| RBAC requester / pm / engineer / admin | `rbac.py` |
| Audit of LLM calls, tools, and signals (tokens, latency, projected cost) | `audit.py` |
| Five mandatory scenarios | `08-scenarios.md`, `backend/tests/test_scenarios.py` |
| Evals with before/after correction accuracy | `evals/run.py` |
| Single container on Render | `Dockerfile`, `render.yaml` |

## Out of scope (write these into `docs/known-limitations.md` at the end)

- Real GitHub pull requests and real production deploys of a patch.
- Training or fine-tuning a model. No labelled corpus exists; evaluation uses unseen wording; classifications must stay explainable.
- Email, Slack, or WhatsApp delivery. Notifications are in-app only.
- Multi-tenant SSO. Demo auth is four static tokens.
- A vector database. Retrieval is keyword overlap plus TF-IDF over a small seeded corpus.
- Automatic merge of an approved patch into `sandbox/`.
- A recorded demo video (the human submits that separately).

## Product name

The UI title is **Casework**. It is an internal desk for collections product and engineering.

## Done-criteria

```bash
test -f docs/plan/01-problem-and-scope.md && echo OK
```

Expected output: `OK`

## Commit message

Included in `docs: add actionable build plan and decision log`.
