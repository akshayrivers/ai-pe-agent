# Eval results

Cases: 6 before, 6 after. Accuracy before: 0.833. Accuracy after: 1.000.

Cost is projected at llama-3.3-70b-versatile rates ($0.59 / 1M input tokens, $0.79 / 1M output tokens). MockLLM did not call a network. Token counts are character-length estimates.

## Before corrections

| id | predicted | true | pass | questions | redundant | tool steps | tokens in | tokens out | projected cost usd | latency ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| evening_calling_extension | feature | config_ops | False | 1 | 0 | 3 | 14440 | 924 | 0.009250 | 7 |
| scenario1_dashboard | bug | bug | True | 1 | 0 | 9 | 40219 | 1598 | 0.024992 | 338 |
| scenario2_productivity | feature | feature | True | 2 | 0 | 5 | 24409 | 1585 | 0.015653 | 5 |
| scenario3_calling_window | config_ops | config_ops | True | 1 | 0 | 7 | 31509 | 1345 | 0.019653 | 3 |
| scenario4_conflict | feature | feature | True | 0 | 0 | 5 | 18233 | 1089 | 0.011618 | 6 |
| scenario5_timezone | bug | bug | True | 0 | 0 | 9 | 40343 | 1527 | 0.025009 | 729 |

Averages: turns 1.83, redundant-question rate 0.000, projected cost $0.017696, latency 181.3 ms.

## After corrections

| id | predicted | true | pass | questions | redundant | tool steps | tokens in | tokens out | projected cost usd | latency ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| evening_calling_extension | config_ops | config_ops | True | 1 | 0 | 7 | 33323 | 1332 | 0.020713 | 3 |
| scenario1_dashboard | bug | bug | True | 1 | 0 | 9 | 40219 | 1598 | 0.024992 | 349 |
| scenario2_productivity | feature | feature | True | 2 | 0 | 5 | 24409 | 1585 | 0.015653 | 6 |
| scenario3_calling_window | config_ops | config_ops | True | 1 | 0 | 7 | 31509 | 1345 | 0.019653 | 3 |
| scenario4_conflict | feature | feature | True | 0 | 0 | 5 | 18233 | 1089 | 0.011618 | 4 |
| scenario5_timezone | bug | bug | True | 0 | 0 | 9 | 40343 | 1527 | 0.025009 | 699 |

Averages: turns 1.83, redundant-question rate 0.000, projected cost $0.019606, latency 177.3 ms.

The evening-calling case is classified as a feature when no correction is loaded, because the scripted policy follows the word add. With the correction loaded, retrieval returns it as a few-shot and the classification becomes config_ops. Scenario 3 does not depend on that correction: the running config and the TRAI rule override the fix-this wording.

## Live

Groq `openai/gpt-oss-20b` answered the first call of the session and then returned a daily token 429. The client switched to Gemini `gemini-3.5-flash-lite` for the rest of the process and recorded `provider=fallback`. `gemini-2.0-flash` and `gemini-2.5-flash` are 404 for this key. These runs used the manual driver, which posts the scenario replies and up to four continue messages. Production sandbox files were not modified.

| case | status | type | calls | tokens in | tokens out | what happened |
| --- | --- | --- | --- | --- | --- | --- |
| scenario 1 | awaiting_approval | bug 0.95 | 21 | 32544 | 3232 | `collection_total` patch passed the spec. Engineer approval pending. |
| scenario 2 | awaiting_approval | feature 0.9 | 29 | 36785 | 3435 | SQL baseline avg_wrapup=750.0, avg_ptp=11.0. PRD approval pending. Several PRD fields were left blank. |
| scenario 3 | awaiting_approval | config_ops 0.95 | 20 | 28020 | 2795 | `read_config` matched the 19:00 rule. Admin `rule_change` pending. No patch. |
| scenario 4 | awaiting_approval | feature 0.95 | 27 | 44946 | 4213 | Open conflict: gross with a separate reversals column versus net inline. Decision still unlocked. PM did not approve in this drive. |
| scenario 5 | awaiting_approval | bug 0.99 | 21 | 33475 | 3058 | `business_date` now uses ZoneInfo. Spec: 4 passed. This is a real fix, not the two failed naive patches the mock script uses. |
| unseen WhatsApp | awaiting_approval | config_ops 0.85 | 32 | 35719 | 3446 | Cited unapproved template and vendor 403 against kb_whatsapp. Admin rule change pending. |
| unseen dialer | awaiting_approval | bug 0.95 | 21 | 32593 | 2480 | Log connect_ms=7920, queue 36. `diagnose_slowness` patch passed the dialer spec. |
| unseen reports | awaiting_approval | config_ops 0.75 | 30 | 37591 | 3672 | After "do not add a download", recorded the finance conflict and a rule-change approval. |
| unseen numbers | awaiting_approval | bug 0.98 | 22 | 38307 | 3415 | First `collection_total` patch failed, the second passed. |

Before this diet, the same dashboard case on Groq was 46 calls, 117,912 input tokens, and 7,865 output tokens, and it did not reach a passing patch. The mock path for that case is now 19 calls, 23,791 in, 1,442 out. The live dashboard case above is 21 calls and 32,544 in.

`python -m evals.run --live` started after those runs. Gemini then returned 429 `generate_content_free_tier_requests` limit 500, so case 6 never called the model. The five cases that did finish were scored from their databases. Strict pass, using the YAML checks, was 0/6. The harness posts the scripted replies and stops, so several cases were still `gathering` with no tool calls. Types stored before the cap: evening `config_ops`, scenario 1 `bug`, scenario 2 `feature`, scenario 3 `enhancement` (the YAML true label is `config_ops`), scenario 4 `feature`. Scenario 1 had reproduced the bug and failed one patch. The runner now sends up to two "please continue" messages on `--live` only. That change was not re-run, because both free quotas were already spent. Mock accuracy is unchanged: 0.833 before corrections, 1.000 after.
