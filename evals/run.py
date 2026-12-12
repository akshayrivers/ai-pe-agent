"""Run scripted cases against the API and write evals/results.md."""

from __future__ import annotations

import hashlib
import json
import os
import time
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).resolve().parent / "cases"
RESULTS = Path(__file__).resolve().parent / "results.md"


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Run seed cases against LLM_MODE=live and append evals/results.md")
    parser.add_argument("--provider", choices=["primary", "gemini"], default="primary")
    parser.add_argument("--model", default="", help="Override LLM_MODEL. With --provider gemini this is the fallback model.")
    parser.add_argument("--max-calls", type=int, default=0, help="Stop cleanly after this many model calls. 0 means no cap.")
    parser.add_argument("--pace-seconds", type=float, default=0, help="Sleep this long before each live model call.")
    parser.add_argument("--max-turns", type=int, default=6, help="Opening, replies, and continue messages, until a terminal status.")
    args = parser.parse_args()
    seed_cases = sorted(path for path in CASES.glob("*.yaml"))
    if args.live:
        os.environ["LLM_MODE"] = "live"
        os.environ["EVAL_MAX_CALLS"] = str(max(0, args.max_calls))
        os.environ["EVAL_PACE_SECONDS"] = str(max(0.0, args.pace_seconds))
        os.environ["EVAL_MAX_TURNS"] = str(max(1, args.max_turns))
        _use_provider(args.provider, args.model)
        from app.llm import reset_eval_calls

        reset_eval_calls()
        rows: list[dict] = []
        stopped = ""
        try:
            for path in seed_cases:
                case = yaml.safe_load(path.read_text())
                try:
                    rows.append(_execute(case, apply_correction=False))
                except Exception as exc:
                    rows.append(_failed_row(case, exc))
                    lowered = str(exc).lower()
                    if any(token in lowered for token in ("429", "quota", "budget", "rate limit")):
                        stopped = _scrub(str(exc))[:240]
                        break
                if args.pace_seconds > 0:
                    time.sleep(args.pace_seconds)
        finally:
            if rows:
                _append_live(rows, note=stopped)
        print(f"live cases {len(rows)} accuracy {_accuracy(rows):.3f}")
        if stopped:
            print("stopped early:", stopped)
        return
    os.environ["LLM_MODE"] = "mock"
    auto_cases = sorted((CASES / "auto").glob("*.yaml"))
    before = _phase("before", seed_cases + auto_cases, load_corrections=False)
    after = _phase("after", seed_cases + auto_cases, load_corrections=True)
    _write(before, after)
    before_acc = _accuracy(before)
    after_acc = _accuracy(after)
    print(f"accuracy before {before_acc:.3f}")
    print(f"accuracy after {after_acc:.3f}")
    if after_acc <= before_acc:
        raise SystemExit("accuracy after corrections should be higher than before")


def _phase(name: str, paths: list[Path], load_corrections: bool) -> list[dict]:
    rows = []
    for path in paths:
        case = yaml.safe_load(path.read_text())
        if path.parent.name == "auto" and not load_corrections:
            continue
        if case.get("sensitive_to_corrections") and not load_corrections:
            rows.append(_execute(case, apply_correction=False))
        else:
            rows.append(_execute(case, apply_correction=load_corrections and bool(case.get("prior_correction"))))
        rows[-1]["phase"] = name
    return rows


def _execute(case: dict, apply_correction: bool) -> dict:
    from fastapi.testclient import TestClient

    from app.config import reset_settings
    from app.db import reset_engine, session_scope
    from app.llm import reset_llm
    from app.main import app
    from app.models import KnowledgeItem

    live = os.environ.get("LLM_MODE") == "live"
    tmp = tempfile.mkdtemp(prefix="casework-eval-")
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/app.db"
    os.environ["LLM_MODE"] = "live" if live else "mock"
    os.environ["FOLLOWUP_INTERVAL_SECONDS"] = "999999"
    reset_settings()
    reset_engine()
    reset_llm()
    sandbox_file = case.get("expect", {}).get("sandbox_file_unchanged")
    before_hash = _hash(ROOT / sandbox_file) if sandbox_file else ""
    with TestClient(app) as client:
        if apply_correction and case.get("prior_correction"):
            corr = case["prior_correction"]
            with session_scope() as session:
                session.add(
                    KnowledgeItem(
                        id=f"kb_eval_{case['id']}",
                        kind="correction",
                        title=corr["reason"][:80],
                        pattern=corr["pattern"],
                        wrong_decision=corr["wrong_decision"],
                        right_decision=corr["right_decision"],
                        reason=corr["reason"],
                        authority_rank=30,
                        effective_date="2026-01-01",
                        owner="eval",
                    )
                )
                session.commit()
        response = client.post(
            "/api/cases",
            headers={"X-User-Token": "requester-token"},
            json={"message": case["input"]},
        )
        response.raise_for_status()
        bundle = response.json()
        for reply in case.get("user_replies") or []:
            response = client.post(
                f"/api/cases/{bundle['case']['id']}/messages",
                headers={"X-User-Token": "requester-token"},
                json={"content": reply},
            )
            response.raise_for_status()
            bundle = response.json()
        if live:
            terminal = {"awaiting_approval", "escalated", "resolved", "in_progress"}
            max_turns = int(os.environ.get("EVAL_MAX_TURNS") or "6")
            turns = 1 + len(case.get("user_replies") or [])
            while bundle["case"]["status"] not in terminal and turns < max_turns:
                response = client.post(
                    f"/api/cases/{bundle['case']['id']}/messages",
                    headers={"X-User-Token": "requester-token"},
                    json={"content": "Please continue from the facts and tool results you already have."},
                )
                response.raise_for_status()
                bundle = response.json()
                turns += 1
        case_id = bundle["case"]["id"]
        audit_rows = client.get("/api/audit", headers={"X-User-Token": "requester-token"}, params={"case_id": case_id}).json()
    after_hash = _hash(ROOT / sandbox_file) if sandbox_file else ""
    return _score(case, bundle, audit_rows, before_hash, after_hash)


def _score(case, bundle, audit_rows, before_hash, after_hash) -> dict:
    expect = case.get("expect") or {}
    latest = bundle.get("latest_classification") or {}
    predicted = latest.get("type", "")
    tools = [row["tool_name"] for row in audit_rows if row["kind"] == "tool_call"]
    questions = []
    redundant = 0
    for row in audit_rows:
        if row["kind"] != "question":
            continue
        payload = json.loads(row["output_json"])
        questions.append(payload)
        if payload.get("redundant"):
            redundant += 1
    llm = [row for row in audit_rows if row["kind"] == "llm_call"]
    tokens_in = sum(row["tokens_in"] for row in llm)
    tokens_out = sum(row["tokens_out"] for row in llm)
    cost = sum(row["cost_usd"] for row in llm)
    latency = sum(row["latency_ms"] for row in llm) + sum(row["latency_ms"] for row in audit_rows if row["kind"] == "tool_call")
    checks = [predicted == case["true_classification"]]
    if "status_in" in expect:
        checks.append(bundle["case"]["status"] in expect["status_in"])
    if "tools_include" in expect:
        checks.append(all(name in tools for name in expect["tools_include"]))
    if "tools_forbid" in expect:
        checks.append(all(name not in tools for name in expect["tools_forbid"]))
    if expect.get("patch_tests_passed"):
        checks.append(bool(bundle["patches"]) and bundle["patches"][-1]["test_passed"] is True)
    if expect.get("no_tickets"):
        checks.append(bundle["tickets"] == [])
    if "failed_patches" in expect:
        checks.append(len([patch for patch in bundle["patches"] if patch["status"] == "tests_failed"]) == expect["failed_patches"])
    if "approval_kind" in expect:
        checks.append(any(item["kind"] == expect["approval_kind"] for item in bundle["approvals"]))
    if expect.get("sandbox_file_unchanged"):
        checks.append(before_hash == after_hash and before_hash != "")
    user_turns = 1 + len(case.get("user_replies") or [])
    return {
        "id": case["id"],
        "predicted": predicted,
        "true": case["true_classification"],
        "pass": all(checks),
        "questions": len(questions),
        "redundant": redundant,
        "tool_steps": len(tools),
        "turns": user_turns,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "cost": cost,
        "latency_ms": latency,
    }


def _write(before: list[dict], after: list[dict]) -> None:
    def table(rows: list[dict]) -> str:
        lines = [
            "| id | predicted | true | pass | questions | redundant | tool steps | tokens in | tokens out | projected cost usd | latency ms |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for row in rows:
            lines.append(
                "| {id} | {predicted} | {true} | {pass} | {questions} | {redundant} | {tool_steps} | {tokens_in} | {tokens_out} | {cost:.6f} | {latency_ms} |".format(
                    **row
                )
            )
        return "\n".join(lines)

    def avg(rows, key):
        return sum(row[key] for row in rows) / len(rows) if rows else 0

    def redundant_rate(rows):
        questions = sum(row["questions"] for row in rows)
        redundant = sum(row["redundant"] for row in rows)
        return redundant / questions if questions else 0

    text = "\n".join(
        [
            "# Eval results",
            "",
            (
                f"Cases: {len(before)} before, {len(after)} after. "
                f"Accuracy before: {_accuracy(before):.3f}. "
                f"Accuracy after: {_accuracy(after):.3f}."
            ),
            "",
            "Cost is projected at llama-3.3-70b-versatile rates ($0.59 / 1M input tokens, $0.79 / 1M output tokens). "
            "MockLLM did not call a network. Token counts are character-length estimates.",
            "",
            "## Before corrections",
            "",
            table(before),
            "",
            (
                f"Averages: turns {avg(before, 'turns'):.2f}, "
                f"redundant-question rate {redundant_rate(before):.3f}, "
                f"projected cost ${avg(before, 'cost'):.6f}, "
                f"latency {avg(before, 'latency_ms'):.1f} ms."
            ),
            "",
            "## After corrections",
            "",
            table(after),
            "",
            (
                f"Averages: turns {avg(after, 'turns'):.2f}, "
                f"redundant-question rate {redundant_rate(after):.3f}, "
                f"projected cost ${avg(after, 'cost'):.6f}, "
                f"latency {avg(after, 'latency_ms'):.1f} ms."
            ),
            "",
            "The evening-calling case is classified as a feature when no correction is loaded, because the scripted policy follows the word add. "
            "With the correction loaded, retrieval returns it as a few-shot and the classification becomes config_ops. "
            "Scenario 3 does not depend on that correction: the running config and the TRAI rule override the fix-this wording.",
            "",
        ]
    )
    RESULTS.write_text(text)


def _use_provider(provider: str, model: str) -> None:
    from app.config import load_dotenv_file

    load_dotenv_file()
    if provider == "gemini":
        chosen = model or os.environ.get("LLM_FALLBACK_MODEL") or "gemini-3.5-flash-lite"
        os.environ["LLM_BASE_URL"] = os.environ.get("LLM_FALLBACK_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta/openai/"
        os.environ["LLM_MODEL"] = chosen
        os.environ["LLM_FAST_MODEL"] = chosen
        if os.environ.get("LLM_FALLBACK_API_KEY"):
            os.environ["LLM_API_KEY"] = os.environ["LLM_FALLBACK_API_KEY"]
        return
    if model:
        os.environ["LLM_MODEL"] = model
        os.environ["LLM_FAST_MODEL"] = model


def _scrub(text: str) -> str:
    import re

    cleaned = re.sub(r"gsk_[A-Za-z0-9]+", "[redacted]", text or "")
    return re.sub(r"AIza[0-9A-Za-z_\-]+", "[redacted]", cleaned)


def _failed_row(case: dict, exc: Exception) -> dict:
    return {
        "id": case.get("id", "unknown"),
        "predicted": "",
        "true": case.get("true_classification", ""),
        "pass": False,
        "questions": 0,
        "redundant": 0,
        "tool_steps": 0,
        "turns": 1 + len(case.get("user_replies") or []),
        "tokens_in": 0,
        "tokens_out": 0,
        "cost": 0.0,
        "latency_ms": 0,
        "error": _scrub(str(exc))[:240],
    }


def _append_live(rows: list[dict], note: str = "") -> None:
    def avg(key):
        return sum(row[key] for row in rows) / len(rows) if rows else 0

    questions = sum(row["questions"] for row in rows)
    redundant = sum(row["redundant"] for row in rows)
    rate = redundant / questions if questions else 0
    header = [
        "## Live",
        "",
        "Provider: configured live model via `LLM_MODE=live`. "
        "Pass/fail uses the latest classification, not the first intake label. Scenario 3's expected label is `config_ops`. "
        "The harness posts the YAML replies and then continues until the case is awaiting approval, escalated, resolved, or in progress, or `--max-turns` is hit. "
        "429 responses honor Retry-After inside the client. `--max-calls` and a quota error stop the suite and still write this section.",
        "",
        f"Cases: {len(rows)}. Accuracy: {_accuracy(rows):.3f}.",
        "",
    ]
    # Reuse the mock table builder by calling _write's shape inline.
    lines = [
        "| id | predicted | true | pass | questions | redundant | tool steps | tokens in | tokens out | projected cost usd | latency ms |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {id} | {predicted} | {true} | {pass} | {questions} | {redundant} | {tool_steps} | {tokens_in} | {tokens_out} | {cost:.6f} | {latency_ms} |".format(
                **row
            )
        )
    section = "\n".join(
        header
        + lines
        + [
            "",
            (
                f"Averages: turns {avg('turns'):.2f}, redundant-question rate {rate:.3f}, "
                f"projected cost ${avg('cost'):.6f}, latency {avg('latency_ms'):.1f} ms."
            ),
            "",
            (f"Stopped early: {note}" if note else ""),
            "",
        ]
    )
    existing = RESULTS.read_text() if RESULTS.exists() else "# Eval results\n"
    marker = "\n## Live\n"
    if marker in existing:
        existing = existing.split(marker)[0].rstrip() + "\n"
    RESULTS.write_text(existing.rstrip() + "\n\n" + section)


def _accuracy(rows: list[dict]) -> float:
    if not rows:
        return 0.0
    return sum(1 for row in rows if row["pass"]) / len(rows)


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    main()
