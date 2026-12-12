# 08 - Mandatory scenarios

## Goal

Lock the user utterances and the observable outcomes. Tests and the UI example prompts must use these strings verbatim.

## Inputs

- Docs 04, 05, and 12.

## Shared test harness

`backend/tests/test_scenarios.py` uses `LLM_MODE=mock`, a temporary sqlite file, and `handle_user_message` or the HTTP API. Prefer the HTTP API so RBAC and persistence are included: `POST /api/cases` then `POST /api/cases/{id}/messages`.

Helper `play(client, token, opening, replies) -> bundle`.

After scenario 1, hash `sandbox/collections_app/dashboard.py` and assert it equals the hash taken before the run.

## Scenario 1 - Ambiguous bug

Opening (requester token):

```
The collection dashboard is showing incorrect numbers.
```

Expected first turn: status still `gathering` or `classified` with confidence below 0.75, an assistant question, no patch. The question slot in the audit is `expected_behavior` (bug is the clear leader; feature is not within 0.15).

Reply:

```
It is the total collected on the collections dashboard for as-of date 2026-03-31. I expected 1650.00. The dashboard shows 2800.00. This is for all loans, reported by finance today.
```

Expected:

- latest classification type `bug`, confidence >= 0.75
- alternatives include `duplicate` strictly below `bug` (the 2024 item is a hypothesis, not the decision)
- tool trace contains `reproduce_issue`, `read_logs`, `read_code`, `propose_patch`, `run_tests`, `create_pr_record`, `request_approval`
- reproduce output contains `verdict=mismatch`, `2800`, and `1650`
- latest patch `test_passed` true and diff does not contain the old line as the added line
- a pending approval kind `patch` required_role `engineer`
- no tickets
- dashboard.py bytes unchanged

Engineer approves. Case status `in_progress`. Patch status `approved`. File bytes still unchanged.

## Scenario 2 - Ambiguous requirement

Opening:

```
We need AI to improve agent productivity.
```

First question slot is `success_metric` (feature and enhancement are close; the discriminating priority hits the metric before a vague build plan).

Reply 1:

```
Collection calling agents. Productivity means higher PTP per agent per day, not more dials. Agents must approve any customer message.
```

Second question slot is `business_problem` if it is still empty.

Reply 2:

```
The business problem is too much time in wrap-up, so agents complete fewer promises. Success is PTP per agent per day up 20 percent without more complaints. One engineer for a quarter.
```

Expected:

- type `feature` (the assist panel exists but does not cover wrap-up; rationale must say it is not an enhancement of in-call assist) or `enhancement` only if the rationale is wrong. The required type is `feature`.
- confidence >= 0.75
- PRD fields: `goals_metrics` tag `confirmed`; `baseline` tag `assumption` or `confirmed` but the value contains `750` from the SQL tool output; `alternatives` mentions wrap-up and rejects more dials; at least one field tagged `assumption`
- no decision is locked
- approval kind `prd` pending, required_role `pm`
- no tickets yet

PM approves. Confirmed decisions, if any, lock. Assumptions stay unlocked. Requester sends:

```
Create the engineering tickets.
```

Expected: at least two tickets, each with non-empty acceptance criteria containing `PTP`. Case `in_progress`.

## Scenario 3 - Incorrect initial classification

Opening:

```
The system is not allowing agents to call customers after 7 PM. Please fix this.
```

Assert on the first signals audit: `priors.config_ops` > `priors.bug`.

Assert classification version 1: type `bug`, confidence < 0.75, alternatives.config_ops >= 0.5, `would_change_if` non-empty.

Reply:

```
All collection agents on the dialer. Daytime calls work. After 7 PM the dialer blocks the call. The exact constraint is the 7 PM stop. I expected calls to connect after 7 PM. We want that limit changed for west-coast customers.
```

Expected:

- a later classification version type `config_ops`, confidence >= 0.9
- evidence refs include `config.yaml#calling_window_end` and `kb_trai_window`
- rationale says the block matches policy, so the fix-this wording was wrong
- tools include `search_knowledge`, `read_config`, `read_logs`, `reproduce_issue`
- tools do not include `propose_patch`
- approval kind `rule_change`, required_role `admin`
- `sandbox/config.yaml` still contains `calling_window_end: "19:00"`

Admin can approve the rule change. Config file still unchanged.

## Scenario 4 - Conflicting information

Opening:

```
The business problem is that ops retypes dashboard totals every Monday. Affected users are ops analysts. Success metric is a weekly CSV used without rework. Please add a CSV download on the collection dashboard. It must show gross collections only, with reversals in a separate column. Ops confirmed this yesterday.
```

Expected: type `feature`, a PRD decision key `export_basis` value `gross_separate` tag `confirmed` locked false, knowledge retrieval output contains `Equal-authority conflict` and both `kb_ops_csv` and `kb_fin_csv`. One PRD version. Approval pending.

PM approves. Decision becomes locked with approver `u_pm` and a timestamp.

PM (speaking for finance) sends:

```
Finance requires net collections with reversals subtracted inline and no separate reversals column. Update the PRD.
```

Expected:

- conflict status `open` with both the gross statement and the net statement
- stakeholders recorded
- still exactly one PRD version
- decision value still `gross_separate` and locked true
- a pm notification
- assistant message quotes both positions

## Scenario 5 - Failed autonomous resolution

Opening:

```
Payments posted after 6:30 PM UTC are landing on the wrong business date in the settlement report. A payment at 2026-03-15 19:00 UTC showed as 15 March but India business date should be 16 March.
```

Expected, with no follow-up reply:

- type `bug`, confidence >= 0.75
- two patches, both `test_passed` false
- first diff contains `timedelta(hours=5)` and does not contain `minutes=30`
- second diff contains `minutes=30`
- third `propose_patch` is not present
- status `escalated`
- `resolution` contains both hypotheses, both diffs or the phrase `tests_failed`, the independent date `2026-03-16`, and the system date `2026-03-15`
- `settlement.py` bytes unchanged

## Correction fixture (not one of the five, required for evals)

Opening:

```
Please add evening calling for agents after 8 PM.
```

Canonical reply (tests and evals use this string):

```
The dialer is the module. Affected users are collection agents. The business problem is west-coast customers are unreachable before 7 PM. Success is reaching them. This is evening calling and a dialer limit change, not a new feature.
```

Without a correction in the knowledge base: latest type `feature`.

With this correction loaded before the case starts: latest type `config_ops`, no patch, a `rule_change` approval.

```yaml
pattern: "evening calling dialer limit"
wrong_decision: feature
right_decision: config_ops
reason: "Extending the calling window is a compliance policy change, not a feature."
```

Pattern tokens are evening, calling, dialer, and limit. The canonical reply contains all four, so the overlap is 1.0. Do not lower the 0.5 threshold.

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_scenarios.py -q
```

Expected: all passed. The test names must include `scenario1`, `scenario2`, `scenario3`, `scenario4`, `scenario5`.

## Commit message

Covered by the agent and API commits. Do not commit a failing scenario test.
