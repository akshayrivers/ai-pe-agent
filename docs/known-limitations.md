# Known limitations

## No live model run in this environment

`GROQ_API_KEY` and `GEMINI_API_KEY` were not set. The five scenarios, the API tests, and `evals/results.md` were verified with `MockLLM` only. The OpenAI-compatible client, retries, fallback, and JSON repair are implemented and unit-tested with a fake transport. They were not exercised against Groq or Gemini.

`MockLLM` follows a script for the five assignment wordings, the evening-calling correction case, and a generic holding reply. An unseen sentence in mock mode will not investigate the sandbox. Set `LLM_MODE=live` for that. The guards (slot choice, stop rule, transitions, patch cap, RBAC) still apply.

## The sandbox is never patched, on purpose

Engineer approval changes the patch record to `approved`. The planted files stay wrong so the next demo can reproduce the same defects. There is no GitHub pull request and no merge.

## Auth and tenancy

Four static tokens identify the demo users. `GET /api/whoami` does not list tokens, but the tokens are in this README and in the UI source. This is not authentication.

SQLite is one writer. Render's free disk is wiped on redeploy. Do not run more than one instance.

## Retrieval

Search is keyword overlap and TF-IDF over a few seeded documents. Paraphrases that share no tokens will miss. There is no embedding index and no fine-tune.

A confirmed fact is updated instead of challenged when the new wording shares at least four tokens with the old one. That keeps "PTP per day" and "PTP per day, up 20 percent" as one fact. A subtler contradiction that shares that much vocabulary will be missed.

Locked-decision conflicts are detected with a phrase list (`net collection`, `gross collection`, and similar) keyed by decision value. A paraphrase outside that list will not open a conflict unless the model calls `record_conflict` itself. The scripted mock does not reach that tool on the scenario 4 path because the phrase list matches the scripted finance message.

## Follow-ups

Notifications are in-app only. Nothing is emailed or posted to Slack. The stale scan uses `updated_at` and does not understand a real calendar. Marking a dashboard ticket done reopens the case because the planted bug is still in the sandbox. That is the check working, not a deploy of the fix.

## Cost and latency

Token counts for the mock are `len(text)//4`. Cost uses the Groq 70B rates above even when the provider string is `mock`. Live calls use the API's usage field when it is present. Mock LLM latency often rounds to 0 ms. Tool latency includes the temp pytest run.

## Docker daemon

`docker build` could not be completed in this session. Docker Desktop's backend started, then exited (`monitor exited: exit status 150`) while trying to open its error window (`unexpected EOF`). The socket `~/.docker/run/docker.sock` never came up. The Dockerfile and `render.yaml` are in the repo. Run the README smoke commands locally once Docker Desktop is running.

## Not done

- A recorded demo video. The assignment asks for one. Record it from the UI.
- WhatsApp, a real dialer, or a production collections database. The sandbox is the only system the tools can see.
- Multi-step patch hunks that are not a single unique snippet replace.
- Automatic resolution of an open stakeholder conflict. A human has to decide. `update_prd` stays blocked while a conflict is open.
- The spec tests under `sandbox/tests/spec` fail if you run them against the real tree. That is the planted state, not a regression in the agent.
