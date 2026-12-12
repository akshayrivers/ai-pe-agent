# Decision log

Approaches considered, rejected, and chosen. This file is part of the submission. Add a "What shipped" note at the end of implementation; do not rewrite the entries above it.

## 1. One tool-calling loop, not a graph framework

Considered LangGraph, a crew of specialist agents, and a Python state machine that calls the model only to paraphrase.

Rejected the graph and the crew. They hide the workflow in framework edges, add dependencies, and are harder to audit. Rejected a fully hardcoded state machine because the assignment asks the system to decide dynamically and the live evaluation will use unseen requests.

Chosen: one loop. The model returns one JSON tool call. Code validates the tool, the status edge, RBAC, the patch attempt cap, and the prerequisites (reproduce, logs, and code before a patch). The five demo scenarios are scripted only inside `MockLLM`, so offline tests are deterministic. Live mode uses the same loop and the same guards.

## 2. Hybrid intake, not a trained classifier

Considered a fine-tuned classifier, a scikit-learn model on hand-labelled prompts, and letting the LLM ask whatever it wants.

Rejected training. There is no labelled corpus. The evaluation uses unseen wording, so a fitted model would be theatre. A learned label also does not explain itself. Rejected unconstrained questions because models re-ask filled slots and wander.

Chosen:

- Deterministic signals (regex priors, entity extraction, TF-IDF duplicate candidates) computed in `signals.py`, logged to the audit, and passed to the model as hints. They are not the decision. Scenario 3 is the proof: the regex leans `config_ops` because the text says "after 7 PM", while the first stored classification is still `bug` until the running config and the TRAI rule are read.
- The model extracts slotted facts with source, confidence, and status `confirmed`, `assumed`, or `contradicted`.
- Code picks the missing slot that best separates the top two candidate types, and refuses a slot that is already filled. The model only writes the question sentence.
- Stop when confidence is at least 0.75 and the type's required slots are filled, or when five questions have been asked. Remaining gaps are stored as explicit assumptions.

## 3. Evidence beats wording, and docs can be stale

Considered classifying scenario 3 as compliance on the first turn because retrieval will find the business rule.

Rejected. A document can be outdated, which the assignment calls out. The running `config.yaml` and the dialer log have to agree with the rule.

Chosen: the first classification may lean `bug` and must record `config_ops` as an alternative with `would_change_if`. After `read_config` and `search_knowledge`, a new classification version says `config_ops`. The path out is a `rule_change` approval for admin, not a code patch. `propose_patch` is rejected while the type is `config_ops`.

## 4. Internal patch records, temp copies only

Considered opening real GitHub pull requests and writing the fix into `sandbox/` when an engineer approves.

Rejected. The brief's "PR" is a reviewable change with tests. Writing the sandbox would destroy the planted defects and make the next demo lie. A real GitHub PR needs credentials and a second repo inside the container.

Chosen: unified diff plus pytest output stored in SQLite. Pytest runs in a temp copy. Engineer approval changes the record's status and does not touch the file. The escalation packet after two failed attempts stores facts, hypotheses, diffs, and test output.

The two-attempt rule is code. After one failure the model must revise. After two, `propose_patch` is refused and `escalate` is allowed. Escalating after exactly one failure is refused so the retry cannot be skipped.

## 5. PRD decisions, assumptions, and conflicts

Considered a single mutable PRD document and silent updates when a second stakeholder disagrees.

Rejected. The assignment requires previously agreed decisions to survive, and it requires conflicts to be visible.

Chosen: versioned PRD snapshots. Every field is tagged `confirmed` or `assumption`. Assumptions cannot be locked. Approval locks confirmed decisions with approver and timestamp. A later message that matches the opposite phrase list for a locked decision writes a conflict with both positions and both stakeholders, notifies the PM, and blocks `update_prd` until the conflict is resolved. Equal-authority knowledge hits that contradict each other are both returned with an explicit note. Retrieval does not pick a winner.

Tickets are created only after the PRD is approved, and each ticket carries acceptance criteria.

## 6. Learning by retrieval, not retraining

Considered fine-tuning on human corrections overnight, and a vector database.

Rejected fine-tuning for the same reasons as entry 2, plus the cost and the lack of a training pipeline on a one-day build. Rejected a vector service to keep the deploy a single container and the scores explainable.

Chosen: `knowledge_items` with kind, version, effective date, owner, authority, and `superseded_by`. Authority order used for ranking is business rule, then correction, then doc, then PRD and resolved bug. Corrections are also returned as a separate few-shot list when the pattern overlaps the query. The model is instructed to follow them and cite the id. The code does not replace the model's type with the correction, because that would be a hidden rule. When a human overrides a classification or rejects a patch, the system stores a correction and appends an eval case file. The eval report states accuracy before those corrections are loaded and after.

A resolved bug is a hypothesis to check in the current code, not an automatic duplicate. The 2024 double-count write-up is seeded so scenario 1 can find it and still classify the live mismatch as a bug.

## 7. Follow-ups without an external messenger

Considered email and Slack.

Rejected for the one-day build and because there is no workspace to send to.

Chosen: an asyncio loop plus `POST /api/followups/tick` for the demo. The scan looks for stale or blocked tickets, pending approvals, and unanswered questions, writes in-app notifications, and posts a progress line for the requester. Marking a ticket done re-runs a linked reproduction check when one exists and asks the requester to confirm. Either failure reopens the case with a reason. All of that is audited. The known-limitations doc states that nothing leaves the app.

## 8. SQLite, one container, mock by default

Considered Postgres and a split frontend host.

Rejected. Render's free web service is one container and the disk is ephemeral. A second service would just add a deploy step.

Chosen: SQLModel and SQLite. React is built in the Docker image and served by FastAPI. `LLM_MODE` defaults to `mock` so the free deploy works before anyone pastes a key. Groq is the primary OpenAI-compatible target and Gemini is the fallback, both configured only by environment variables.

## 9. Projected token cost

Considered omitting cost in mock mode because the price is zero.

Rejected. The assignment asks for cost awareness, and a column of zeros hides the token volume.

Chosen: store approximate tokens (`usage` when live, otherwise characters/4) and a projected USD cost at the published ballpark for `llama-3.3-70b-versatile` ($0.59 / 1M input, $0.79 / 1M output). The audit JSON says the figure is a projection. It is not an invoice.

## 10. Demo auth

Considered OAuth.

Rejected as out of scope for a take-home that must be clickable tomorrow.

Chosen: four seeded tokens and an `X-User-Token` header. The UI role switcher selects among them. This is documented as a limitation, not as security.

## What shipped

The loop, intake, sandbox, five scenarios, evals, and the API match the plan and the intake amendment. Patches gained `old_snippet` and `new_snippet` columns so a later `run_tests` call can reapply the change to a fresh temp copy. The case bundle adds parsed `signals`, `evidence_refs`, `alternatives`, and PRD `content` next to the stored JSON strings. Doc 06 records that.

`MockLLM` is the stand-in for the hosted model. A same-fact elaboration that shares four or more tokens updates the fact instead of opening a challenge, so "PTP per day" and "PTP per day, up 20 percent" stay one slot. That rule is in `known-limitations.md`.

## 11. Which Groq model

Considered keeping `llama-3.3-70b-versatile` as the default because that was the original choice.

Rejected for this key. Groq returns 404 `model_not_found`. Listing `/models` showed `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b` as the usable chat models.

Chosen: `openai/gpt-oss-20b` as both `LLM_MODEL` and `LLM_FAST_MODEL`. `gpt-oss-120b` answered a short JSON call but did not return a full tool prompt within 75 seconds, so it is not the default. Intake calls use the fast model even if `LLM_MODEL` is later pointed at 120b. JSON mode stays on. When Groq rejects a native tool call with `tool_use_failed`, `failed_generation` is accepted as the tool JSON. Daily token quota on the free tier (200k) is a real limit and stopped a complete live eval pass.

Live verification used Groq `openai/gpt-oss-20b`. The dashboard complaint was classified as a bug, reproduced as 2800 versus 1650, and a first patch failed the spec test because reversed rows were still included. A passing patch was not finished before the token cap. Mock tests still pass, and `python -m evals.run --live` is implemented for a later run when the quota resets.


## 12. Whole-function patches, a smaller prompt, and a quota fallback

Considered keeping exact `old_snippet` / `new_snippet` matching because the mock scenarios already used it.

Rejected after the live dashboard run. The model rewrote a nearby line, the unique-substring match failed, and the investigation spent tokens on a patch that could not be applied. Exact source copies are brittle once the model paraphrases whitespace.

Chosen: the model returns `relative_path`, `function_name`, and the full new function. `ast` finds the function's line range, including decorators, and the unified diff is still what the PR record stores. A file under 150 lines can be replaced wholesale via `new_source`. Each `run_tests` reapplies that function onto a fresh copy of the original sandbox file.

The same live dashboard case (`case_9386c7ac8694`) spent 117,912 input tokens and 7,865 output tokens across 46 calls. Classify alone was 22 calls and 55,017 input tokens because every tool reclassified. Chosen cuts. The same scenario on the mock path afterwards is 19 calls, 23,791 input tokens, and 1,442 output tokens (classify 7/7,204, tool steps 9/14,777). Other mock cases: scenario 2 is 14,731 in, scenario 3 is 20,721 in, scenario 4 is 11,082 in, scenario 5 is 22,626 in. Cuts: compact facts, last four user texts, last four tool outputs capped around 1,600 characters, shorter retrieval excerpts, a 6,500 character observation cap, per-purpose `max_tokens`, and reclassification only after evidence tools (`reproduce_issue`, `read_code`, `read_logs`, `read_config`, `search_knowledge`, `query_sandbox_db`, `run_tests`).

On HTTP 429 or a daily-token quota error the client switches to `LLM_FALLBACK_*` for the rest of the process cooldown (parsed from "try again in", otherwise 15 minutes) and writes `fallback_reason` on the audit row. Gemini is called through its OpenAI-compatible base URL without Groq's `reasoning_effort` field, still asking for a JSON object, and dropping JSON mode if that endpoint rejects it. The default fallback model is `gemini-3.5-flash-lite`. New Gemini keys reject `gemini-2.0-flash` and `gemini-2.5-flash` with a 404 that names this model, and it accepts the same JSON object mode.

The live check after this change used Groq until the daily token cap, then Gemini. Scenario 1's `collection_total` patch passed. Scenario 3 became `config_ops` with an admin rule-change and no code patch. Scenario 5's live model replaced `business_date` with a ZoneInfo conversion that passed the spec, so it did not walk the two failed naive patches the mock uses to show escalation. A wrong-file function name no longer replaces a short module, and a patch with no spec is marked rejected instead of retried. Gemini's free tier then hit 500 requests per day, so `python -m evals.run --live` did not finish. Strict YAML pass on the five cases that stored a result was 0/6 because the harness had not yet continued past an open question. `--live` now sends two continue messages. That was not re-run.

## 13. Demo failures without burning another quota day

Considered treating a correct live timezone fix as the end of scenario 5.

Rejected for the demo. Evaluators may inject failures, and the assignment's scenario 5 is the case that escalates after two failed patches. A ZoneInfo fix that passes the old spec never reaches that beat.

Chosen: the spec now includes 2026-07-15 04:30 UTC in America/New_York. That instant is 15 July in EDT and 14 July under a fixed UTC-5 offset, so a plausible single-offset fix fails for real. `POST /api/faults` (admin only) can still force `run_tests` to fail, corrupt the next model responses, raise one tool, or skip the primary provider. Each fired fault is an audit row and a system message. Empty PRD fields are sent back once and then written into `open_questions` instead of being stored blank. The live eval harness keeps going until the case is waiting or finished, paces calls, and writes a partial table if the budget or a 429 stops it. None of that was re-checked with a live model. Both free quotas were already spent.
