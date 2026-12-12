# 09 - Evals

## Goal

A runner that executes scripted cases against the real API and MockLLM, writes `evals/results.md`, and reports accuracy before corrections and after corrections.

## Inputs

- Doc 08 utterances.
- Doc 12 correction file shape.

## Files

```
evals/__init__.py
evals/__main__.py
evals/run.py
evals/cases/scenario1_dashboard.yaml
evals/cases/scenario2_productivity.yaml
evals/cases/scenario3_calling_window.yaml
evals/cases/scenario4_conflict.yaml
evals/cases/scenario5_timezone.yaml
evals/cases/evening_calling_extension.yaml
evals/cases/auto/.gitkeep
evals/results.md
```

`python -m evals.run` from the repo root with `PYTHONPATH=backend` (and `PYTHONPATH` also including the repo root so `evals` imports). The module lives in `evals/run.py`. `__main__.py` calls `run.main`.

## Case YAML

```yaml
id: scenario1_dashboard
title: Ambiguous bug
origin: seed
true_classification: bug
input: "The collection dashboard is showing incorrect numbers."
user_replies:
  - "It is the total collected on the collections dashboard for as-of date 2026-03-31. I expected 1650.00. The dashboard shows 2800.00. This is for all loans, reported by finance today."
sensitive_to_corrections: false
expect:
  status_in: [awaiting_approval, in_progress]
  tools_include: [reproduce_issue, propose_patch, run_tests, create_pr_record]
  patch_tests_passed: true
  no_tickets: true
  sandbox_file_unchanged: sandbox/collections_app/dashboard.py
```

Scenario 3 `true_classification: config_ops`, `tools_forbid: [propose_patch]`, `approval_kind: rule_change`.

Scenario 5 `true_classification: bug`, `expect.status_in: [escalated]`, `expect.failed_patches: 2`.

Scenario 4 expects `true_classification: feature` on the opening flow. The conflict step is not required in the yaml runner if it is covered in `test_scenarios.py`. The yaml still runs the opening plus, after the agent pauses for approval, the runner does not approve unless `approve_prd: true`. Set `approve_prd: false` for scenario 4 and expect status `awaiting_approval`.

Evening case:

```yaml
id: evening_calling_extension
origin: seed
true_classification: config_ops
sensitive_to_corrections: true
input: "Please add evening calling for agents after 8 PM."
user_replies:
  - "The dialer is the module. Affected users are collection agents. The business problem is west-coast customers are unreachable before 7 PM. Success is reaching them. This is evening calling and a dialer limit change, not a new feature."
prior_correction:
  pattern: "evening calling dialer limit"
  wrong_decision: feature
  right_decision: config_ops
  reason: "Extending the calling window is a compliance policy change, not a feature."
expect:
  approval_kind: rule_change
  tools_forbid: [propose_patch]
```

Phase `before` does not insert `prior_correction`. The evening case then classifies as `feature` and fails the true label. The five mandatory cases pass. Accuracy before is 5/6.

Phase `after` inserts the `prior_correction` as a knowledge row before the case starts, and also loads any `evals/cases/auto/*.yaml` the same way. Evening passes. Accuracy after is 6/6 plus auto cases.

Auto yaml files produced by the app during a pytest run must not be required for the committed `results.md`. The runner may include them when present. Delete stray auto files before generating the committed report. `.gitignore` ignores `evals/cases/auto/*.yaml`.

## Metrics in results.md

Write markdown with:

- a one-line summary: cases, accuracy before, accuracy after
- a table per phase: id, predicted type, true type, pass, questions, redundant questions, tool steps, tokens in, tokens out, projected cost usd, latency ms
- averages: turns (user messages), redundant-question rate, cost, latency
- a short note that cost is projected at llama-3.3-70b-versatile rates and that MockLLM did not call a network

Redundant-question rate is the count of question audit rows with `redundant: true` divided by question rows, across the phase. Expected 0.

A case passes when the latest classification type equals `true_classification` and every `expect` field holds.

## How incorrect decisions enter the knowledge base

1. `POST /api/cases/{id}/classifications` or a patch rejection or feedback with a correction string.
2. A `knowledge_items` row of kind `correction` is stored.
3. `evals/cases/auto/regression_<id>.yaml` is appended with the pattern as `input` and `true_classification` set to the human's decision.
4. The next `python -m evals.run` includes that file in the after phase only.

Retrieval of that row is few-shot text in the observation. The loop does not overwrite the model type in code. MockLLM follows the few-shot, which is the offline stand-in for the prompt instruction. The test `test_correction_changes_evening_case` asserts the type flip. The test `test_prompt_mentions_corrections` asserts the tool-step or classify prompt string contains the correction id when one was retrieved.

## Done-criteria

```bash
cd /Users/vinodakshat/Desktop/ai-pe-agent
PYTHONPATH=backend:. .venv/bin/python -m evals.run
test -f evals/results.md && echo EVALS_WRITTEN
```

Expected: exit 0, `EVALS_WRITTEN`, and `evals/results.md` contains `accuracy before` and `accuracy after` with after greater than before.

## Commit message

```
test(evals): add scenario cases and results report
```
