# Architecture

Casework is one process. FastAPI serves the JSON API and, when `frontend/dist` exists, the built React app. State is a single SQLite file. The sandbox is a second SQLite file plus a Python package, log file, and YAML config. The agent reads those. It never writes them.

## Loop

Each user message:

1. `signals.analyze` computes keyword priors, entities, and TF-IDF duplicate candidates. The result is stored on the case and in `audit_events`. It is a hint. Scenario 3 is the check: the regex leans `config_ops` because the text says "after 7 PM", and the first stored classification is still `bug`.
2. Knowledge retrieval returns top hits, equal-authority conflicts, and correction few-shots whose pattern overlaps the text.
3. The model extracts slotted facts (source, confidence, status). A confirmed fact is not overwritten by a different value. A large token overlap is treated as a more specific wording of the same fact. A real clash is stored as `contradicted` and the next question challenges it.
4. The model classifies. Code checks the schema and stores a new version, marking the previous row superseded. Classification runs again after every tool except `ask_user`.
5. If a locked decision's opposite phrase is in the new message, the loop writes a conflict with both positions and stops. It does not call `update_prd`.
6. While the case is still gathering, code picks the one missing slot that best separates the top two candidate types. The model only writes the sentence. The turn stops. This repeats until confidence is at least 0.75 and the type's required slots are filled, or five questions have been asked. Gaps become facts with status `assumed`.
7. The tool loop then lets the model pick one tool at a time. Code rejects illegal status edges, a code patch for `config_ops` or a feature, a patch before reproduction plus logs plus code, a third patch, escalation after exactly one failure, tickets before an approved PRD, and a rule-change approval before config and a knowledge search.

The live client and `MockLLM` see the same observation JSON. The mock's scenario scripts exist so tests, evals, and an offline demo are deterministic. They are not a graph the live model is forced to walk. The guards above apply to both.

## Bug path and PRD path

A bug is reproduced by a query that does not call the buggy function, then compared with the function output. Logs and code come next. `propose_patch` builds a unified diff from a unique snippet and stores it. `run_tests` copies the sandbox to a temp directory, applies that snippet there, and runs the mapped spec file. The source tree is not modified. Two failed attempts produce an escalation packet with facts, hypotheses, diffs, and test output.

A feature PRD stores every field as `confirmed` or `assumption`. Assumptions cannot be locked. Approval locks confirmed decisions with the approver and a timestamp. Tickets are created only after that approval, and each one needs acceptance criteria.

`config_ops` opens a `rule_change` approval for an admin. Approving it does not edit `config.yaml`.

## Ownership

An asyncio task sleeps `FOLLOWUP_INTERVAL_SECONDS` (default 300) and scans for stale tickets, pending approvals, and unanswered questions. `POST /api/followups/tick` runs the same scan immediately. Notifications stay in the app. Marking a ticket done re-runs a linked reproduction check when one exists. A mismatch reopens the case. A manual ticket waits for the requester to confirm. A no reopens the case.

## Learning

Corrections are knowledge rows, not training data. Retrieval prefers non-superseded items and ranks business rules above corrections, then documents, then PRDs and past bugs. Equal-authority contradictions are both returned. A human classification override or a rejected patch writes a correction and appends `evals/cases/auto/regression_<id>.yaml`. The eval report states accuracy before those corrections are loaded and after.

## Audit

Every signal pass, retrieval, model call, tool call, and approval decision is a row with input, output, token estimates, latency, and a projected USD cost at the published ballpark for `llama-3.3-70b-versatile` ($0.59 / 1M input, $0.79 / 1M output). The figure is a projection, including for `MockLLM`.
