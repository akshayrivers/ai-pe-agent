# Casework demo

Recorded on 13 December 2026 against a local server (`LLM_MODE=live`, `GET /api/health` ok, UI at `http://127.0.0.1:8000`).

A one-call probe of both providers succeeded before the walkthrough. During the walkthrough Groq `openai/gpt-oss-20b` returned 429. The app then used its configured Gemini fallback (`gemini-3.5-flash-lite`) for most later calls (99 fallback, 64 primary). The demo stayed on the live client. It was not switched to `LLM_MODE=mock`.

Roles used: Riya Sen (requester), Arun Mehta (pm), Dev Shah (engineer), Noor Khan (admin).

## Video

`casework-demo.mp4` is a real screen capture, not generated footage.

- ffmpeg `avfoundation` device `Capture screen 0`, cropped to the in-app browser panel (1230×1764), 8 fps, silent.
- The raw capture is 38 minutes because each live turn waits on the model.
- The published file keeps a frame when the picture changes, and otherwise keeps one frame every 1.2 seconds, then plays that cut slightly faster. Duration is 6 minutes 58 seconds. Size is about 39 MB.
- The panel is narrower than 960px, so the UI is the stacked layout. The macOS dock is visible along the bottom of the crop.

## Screenshots

| File | What it shows |
| --- | --- |
| `screenshots/01-scenario1-gathering.png` | Dashboard-numbers case still gathering. The agent asks what the numbers should be. Classification `bug` (0.80). |
| `screenshots/02-scenario1-proposed-diff.png` | Proposed `collection_total` diff that stops adding `amount + allocated`. |
| `screenshots/03-scenario1-patch-approval.png` | Spec test `1 passed`, and pending patch approvals that require an engineer. |
| `screenshots/04-scenario1-engineer-approved.png` | Dev Shah approved the patch. The case is in progress. |
| `screenshots/05-scenario2-gathering.png` | Productivity case gathering. The agent asks how productivity will be measured. Classification `feature` (0.75). |
| `screenshots/06-scenario2-feature-prd.png` | Classification `feature` at 0.98, with enhancement far behind. |
| `screenshots/07-scenario2-prd-fields.png` | PRD: wrap-up problem, collection agents, 20 percent PTP goal, dials as a non-goal. Baseline is an assumption. |
| `screenshots/08-scenario2-pm-approved.png` | Arun Mehta approved that PRD. |
| `screenshots/09-scenario2-tickets.png` | One open ticket, "Implement automated summary for wrap-up". |
| `screenshots/10-scenario3-initial-classification.png` | Calling-window case. First stored label is `config_ops` (0.85), citing `kb_trai_window`, not a bug. |
| `screenshots/11-scenario3-rule-change.png` | Pending `rule_change` approvals for an admin. No patch. |
| `screenshots/12-scenario3-admin-approved.png` | Noor Khan approved a rule change. Still no patch and no PRD. `sandbox/config.yaml` still has `calling_window_end: "19:00"`. |
| `screenshots/13-scenario4-conflict.png` | Open conflict: ops wants gross collections with a separate reversals column; finance wants net inline. PRD approval pending for a PM. |
| `screenshots/14-scenario4-decision-locked.png` | `export_basis` confirmed and locked by Arun Mehta. The conflict stays open. |
| `screenshots/15-scenario5-zoneinfo-pass.png` | Settlement patch uses `ZoneInfo`. Spec tests passed (`5 passed`). |
| `screenshots/16-metrics-fault-on.png` | Metrics (tokens, cost, latency) and fault mode `force_test_failure` applied by Noor. |
| `screenshots/17-scenario5-fault-escalation.png` | After the rerun, the case is escalated. The timeline shows `test_dst_late_night_settlement_not_fixed_eastern_offset` (14 July vs 15 July). |
| `screenshots/18-audit-timeline.png` | Audit rows for the settlement case with tokens in/out, latency, and cost. The header shows the running total. |
| `screenshots/19-human-override.png` | Noor overrode the calling-window case. Latest classification is `config_ops`, confidence 1.00, source `human`. |

## What the live model did differently from the mock script

The sandbox files were not edited. `dashboard.py`, `settlement.py`, and `config.yaml` are unchanged on disk.

**Scenario 1.** The first label was `bug` at 0.80 while the case was still gathering, so the first turn asked a question even though confidence was already at the stop threshold. The model then spent the 12-step turn on repeated `propose_patch` calls before `read_logs`, and stopped with a proposed diff and no test run. A follow-up ("run the tests and request engineer approval") produced a passing spec test and engineer approvals. Dev approved one of three duplicate approvals, and the case moved to `in_progress`. The approval target was the patch id, so the patch row stayed `tests_passed` instead of `approved`.

**Scenario 2.** Intake asked extra questions and recorded a contradicted `exact_constraint` ("one engineer for a quarter" versus "agents must approve messages"). The required type is `feature`, which is what stuck (0.98). The PRD baseline is an assumption that cites `kb_productivity`. It does not quote the SQL baseline of about 750 seconds of wrap-up and about 11 PTP. Alternatives says "None considered yet"; the non-goal is more dials. Ticket creation made one ticket. Its acceptance text is about wrap-up time, not the word PTP. Arun approved the PRD. Dev was not asked to approve it.

**Scenario 3.** The first stored label was already `config_ops` at 0.85. The mock script expects a low-confidence `bug` first. The live model later flipped to `enhancement` and then back to `config_ops` at 0.92. It read `calling_window_end: 19:00`, searched the TRAI note, and requested `rule_change` approvals. There is no code patch. Noor approved one of three duplicate approvals. Two stayed pending, so the case status stayed `awaiting_approval`. Approving did not change `config.yaml`.

**Scenario 4.** The model opened the gross-versus-net conflict during the draft, before a separate finance message, and it wrote two PRD versions. The locked decision value is the sentence "gross collections with separate reversals", not the token `gross_separate`. Arun's approval locked it. The open conflict still shows both the ops position and the finance position.

**Scenario 5.** The live model wrote a `ZoneInfo` fix on the first attempt and the spec file passed (5 tests). That is the path the runbook describes for a correct live patch. Noor then set Metrics fault mode to `force_test_failure` and Riya asked for the tests to be run again. `run_tests` still ran pytest, then the injected fault appended `test_dst_late_night_settlement_not_fixed_eastern_offset`. A second patch also failed, the audit has `fault` events, and the case status is `escalated`. The fault was turned off afterward (`mode` is `off`).

**Override.** On the calling-window case, Noor submitted type `config_ops`, reason "Extending the calling window is a compliance policy change, not a feature.", and pattern `evening calling dialer limit`. The new row is source `human`. The model label was already `config_ops`, so this confirms that label rather than flipping a `feature` label. A follow-up "evening calling" case was not opened.
