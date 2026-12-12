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

`python -m evals.run --live` is implemented. It was not completed. Groq's daily token cap for `openai/gpt-oss-20b` on this key is 200,000 tokens and the manual sessions had used about 198,600. The runner will append this section with accuracy, turns, redundant-question rate, tokens, latency, and projected cost when the quota allows a full pass.

A manual live session on `openai/gpt-oss-20b` did classify the collection-dashboard complaint as a bug, ask for the expected total, and reproduce 2800.00 against an independent 1650.00. The first code patch failed the spec test. See `docs/known-limitations.md`.

