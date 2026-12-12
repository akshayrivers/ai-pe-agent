# Known limitations

## Live Groq model

`llama-3.3-70b-versatile` returns `model_not_found` on this Groq key. The account's chat models include `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, and `qwen/qwen3.8-27b`. A short JSON call to `openai/gpt-oss-120b` succeeded, but a normal tool prompt did not return within 75 seconds. The default `LLM_MODEL` and `LLM_FAST_MODEL` are therefore `openai/gpt-oss-20b`. Tool steps can be pointed at `openai/gpt-oss-120b` by setting `LLM_MODEL` if the account's latency allows it. Intake calls (extract, phrase, classify, contradiction check) always use `LLM_FAST_MODEL`.

With `response_format=json_object`, gpt-oss sometimes emits a native tool call and Groq answers 400 `tool_use_failed`. The client reads `failed_generation` and treats that as the tool JSON. 429s back off. Other 4xx errors are not retried. A daily token cap (200,000 tokens on this key) was already spent, so the live scenarios ran on Groq for the first call and then on Gemini `gemini-3.5-flash-lite` through the OpenAI-compatible endpoint. `gemini-2.0-flash` and `gemini-2.5-flash` return 404 for this key. Gemini's free tier then hit 500 requests/day during `python -m evals.run --live`, so that command did not finish case 6. The mock eval table is unchanged.

`MockLLM` is still the offline path. Unseen sentences in mock mode do not investigate the sandbox.

## What the live model actually did

On "The collection dashboard is showing incorrect numbers" the later live run classified a bug at 0.95, reproduced 2800 against 1650, and replaced `collection_total`. The spec test passed and an engineer approval is pending. The planted file was not modified. An earlier Groq attempt failed the spec because reversed rows stayed in the total, then could not apply a snippet. Patches now replace one function by AST line range. A named function that is not in the file is rejected. A file under 150 lines is replaced only when `new_source` is sent. `run_tests` on a file with no spec marks the patch rejected instead of calling pytest forever.

A vague fact such as module `dashboard` is replaced, not challenged, when the next value contains it (`collections dashboard`). A short confirmed fact (three tokens or fewer) is treated as a refinement when a longer value arrives. Real conflicts on locked decisions go through an LLM check. The phrase list is only a pre-signal in that prompt. The mock still treats a positive pre-signal as a contradiction so the scripted scenario 4 test stays stable.

## The sandbox is never patched, on purpose

Engineer approval changes the patch record to `approved`. The planted files stay wrong so the next demo can reproduce the same defects. There is no GitHub pull request and no merge.

## Auth and tenancy

Four static tokens identify the demo users. `GET /api/whoami` does not list tokens, but the tokens are in this README and in the UI source. This is not authentication.

SQLite is one writer. Render's free disk is wiped on redeploy. Do not run more than one instance.

## Retrieval

Search is keyword overlap and TF-IDF over a few seeded documents. Paraphrases that share no tokens will miss. There is no embedding index and no fine-tune.

A confirmed fact is updated instead of challenged when the new wording shares at least four tokens with the old one. That keeps "PTP per day" and "PTP per day, up 20 percent" as one fact. A subtler contradiction that shares that much vocabulary will be missed.

Locked-decision conflicts are decided by the model (`check_contradiction`). A phrase list is only a pre-signal in that prompt. In mock mode the scripted model treats a positive pre-signal as a contradiction so scenario 4 stays deterministic. A live model can miss a paraphrase or flag a message that is only a clarification.

## Follow-ups

Notifications are in-app only. Nothing is emailed or posted to Slack. The stale scan uses `updated_at` and does not understand a real calendar. Marking a dashboard ticket done reopens the case because the planted bug is still in the sandbox. That is the check working, not a deploy of the fix.

## Cost and latency

Token counts for the mock are `len(text)//4`. Cost uses the Groq 70B rates above even when the provider string is `mock`. Live calls use the API's usage field when it is present. Mock LLM latency often rounds to 0 ms. Tool latency includes the temp pytest run.

## Docker

An earlier attempt to start Docker Desktop exited before the socket existed (`monitor exited: exit status 150`). The container definition on main is the later deploy commit, which listens on Render's `PORT` and runs as non-root. Run the README smoke commands once the Docker daemon is up.

## Not done

- A recorded demo video. The assignment asks for one. Record it from the UI.
- WhatsApp, a real dialer, or a production collections database. The sandbox is the only system the tools can see.
- A patch that changes two functions, or a file of 150 lines or more without a named function. The apply path replaces one function, or the whole file when it is shorter than 150 lines.
- Automatic resolution of an open stakeholder conflict. A human has to decide. `update_prd` stays blocked while a conflict is open.
- The spec tests under `sandbox/tests/spec` fail if you run them against the real tree. That is the planted state, not a regression in the agent.

## Fault injection and the live eval

`python -m evals.run --live` is still incomplete. Groq's daily token cap and Gemini's 500 requests/day were both spent on 13 Dec 2026. What was verified live before that, on Gemini after the first Groq call: scenario 1 passed a `collection_total` patch in 21 calls and 32,544 input tokens (the earlier Groq run was 46 calls and 117,912 input tokens and did not pass); scenario 2 was a feature with wrap-up 750 and PTP 11; scenario 3 was `config_ops` with an admin rule change and no patch; scenario 4 kept an open gross-versus-net conflict; scenario 5's live model passed a `ZoneInfo` fix, so it did not escalate. Unseen WhatsApp was `config_ops`, the slow dialer was a passing `diagnose_slowness` patch, the report contradiction was recorded, and "collection numbers are not matching" failed once then passed.

The harness scores the latest classification. Scenario 3's expected label is `config_ops`. An early stop used to score the intake label instead. `--live` now continues until a terminal or awaiting status, and `--max-calls` writes partial results. That continue path was not re-run against a live model.

A summer New York settlement case is in the spec suite so a fixed UTC-5 offset fails even when a January case passes. `force_test_failure` is the backup when a correct fix would otherwise pass. Blank PRD fields are rejected once, then stored as open questions.
