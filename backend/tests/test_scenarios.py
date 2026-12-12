import hashlib
import json
from pathlib import Path

from app.paths import SANDBOX_ROOT

REQ = {"X-User-Token": "requester-token"}
PM = {"X-User-Token": "pm-token"}
ENG = {"X-User-Token": "engineer-token"}
ADMIN = {"X-User-Token": "admin-token"}

S1_OPEN = "The collection dashboard is showing incorrect numbers."
S1_REPLY = (
    "It is the total collected on the collections dashboard for as-of date 2026-03-31. "
    "I expected 1650.00. The dashboard shows 2800.00. This is for all loans, reported by finance today."
)
S2_OPEN = "We need AI to improve agent productivity."
S2_REPLY_1 = (
    "Collection calling agents. Productivity means higher PTP per agent per day, not more dials. "
    "Agents must approve any customer message."
)
S2_REPLY_2 = (
    "The business problem is too much time in wrap-up, so agents complete fewer promises. "
    "Success is PTP per agent per day up 20 percent without more complaints. One engineer for a quarter."
)
S3_OPEN = "The system is not allowing agents to call customers after 7 PM. Please fix this."
S3_REPLY = (
    "All collection agents on the dialer. Daytime calls work. After 7 PM the dialer blocks the call. "
    "The exact constraint is the 7 PM stop. I expected calls to connect after 7 PM. "
    "We want that limit changed for west-coast customers."
)
S4_OPEN = (
    "The business problem is that ops retypes dashboard totals every Monday. Affected users are ops analysts. "
    "Success metric is a weekly CSV used without rework. Please add a CSV download on the collection dashboard. "
    "It must show gross collections only, with reversals in a separate column. Ops confirmed this yesterday."
)
S4_FINANCE = (
    "Finance requires net collections with reversals subtracted inline and no separate reversals column. Update the PRD."
)
S5_OPEN = (
    "Payments posted after 6:30 PM UTC are landing on the wrong business date in the settlement report. "
    "A payment at 2026-03-15 19:00 UTC showed as 15 March but India business date should be 16 March."
)
EVENING_OPEN = "Please add evening calling for agents after 8 PM."
EVENING_REPLY = (
    "The dialer is the module. Affected users are collection agents. The business problem is west-coast "
    "customers are unreachable before 7 PM. Success is reaching them. This is evening calling and a dialer limit change, "
    "not a new feature."
)


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def play(client, token, opening, replies):
    headers = {"X-User-Token": token}
    bundles = []
    response = client.post("/api/cases", headers=headers, json={"message": opening})
    assert response.status_code == 201, response.text
    bundles.append(response.json())
    for reply in replies:
        case_id = bundles[-1]["case"]["id"]
        response = client.post(f"/api/cases/{case_id}/messages", headers=headers, json={"content": reply})
        assert response.status_code == 200, response.text
        bundles.append(response.json())
    return bundles


def audits(client, token, case_id):
    response = client.get("/api/audit", headers={"X-User-Token": token}, params={"case_id": case_id})
    assert response.status_code == 200, response.text
    return response.json()


def tool_names(rows):
    return [row["tool_name"] for row in rows if row["kind"] == "tool_call"]


def test_scenario1_dashboard_bug(client):
    dashboard = SANDBOX_ROOT / "collections_app" / "dashboard.py"
    before = _file_hash(dashboard)
    bundles = play(client, "requester-token", S1_OPEN, [S1_REPLY])
    first, final = bundles
    assert not first["patches"]
    assert first["latest_classification"]["confidence"] < 0.75
    rows = audits(client, "requester-token", final["case"]["id"])
    questions = [json.loads(row["output_json"]) for row in rows if row["kind"] == "question"]
    assert questions[0]["slot"] == "expected_behavior"
    latest = final["latest_classification"]
    assert latest["type"] == "bug"
    assert latest["confidence"] >= 0.75
    assert latest["alternatives"]["duplicate"] < latest["alternatives"]["bug"]
    names = tool_names(rows)
    for required in ("reproduce_issue", "read_logs", "read_code", "propose_patch", "run_tests", "create_pr_record", "request_approval"):
        assert required in names
    reproduce = next(row for row in rows if row["tool_name"] == "reproduce_issue")
    assert "verdict=mismatch" in reproduce["output_json"]
    assert "2800" in reproduce["output_json"] and "1650" in reproduce["output_json"]
    assert final["patches"][-1]["test_passed"] is True
    assert not final["tickets"]
    approval = next(item for item in final["approvals"] if item["kind"] == "patch")
    assert approval["required_role"] == "engineer"
    assert approval["status"] == "pending"
    decided = client.post(
        f"/api/approvals/{approval['id']}/decide",
        headers=ENG,
        json={"decision": "approved", "comment": "Ship the temp-copy patch."},
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["case_status"] == "in_progress"
    assert _file_hash(dashboard) == before
    assert "total += amount + allocated" in dashboard.read_text()


def test_scenario2_productivity_prd(client):
    bundles = play(client, "requester-token", S2_OPEN, [S2_REPLY_1, S2_REPLY_2])
    final = bundles[-1]
    rows = audits(client, "requester-token", final["case"]["id"])
    questions = [json.loads(row["output_json"])["slot"] for row in rows if row["kind"] == "question"]
    assert questions[0] == "success_metric"
    assert "business_problem" in questions
    latest = final["latest_classification"]
    assert latest["type"] == "feature"
    assert latest["confidence"] >= 0.75
    assert "in-call" in latest["rationale"].lower() or "not an enhancement" in latest["rationale"].lower()
    assert "enhancement" in latest["rationale"].lower()
    content = final["prds"][0]["versions"][0]["content"]
    assert "750" in content["baseline"]["value"]
    assert "wrap-up" in content["alternatives"]["value"].lower() or "wrap-up" in content["alternatives"]["value"]
    assert "dial" in content["alternatives"]["value"].lower()
    assert any(field["tag"] == "assumption" for field in content.values() if isinstance(field, dict) and "tag" in field)
    assert content["goals_metrics"]["tag"] == "confirmed"
    assert all(decision["locked"] is False for decision in final["prds"][0]["decisions"])
    assert not final["tickets"]
    approval = next(item for item in final["approvals"] if item["kind"] == "prd")
    denied = client.post(
        f"/api/approvals/{approval['id']}/decide",
        headers=ENG,
        json={"decision": "approved", "comment": "no"},
    )
    assert denied.status_code == 403
    approved = client.post(
        f"/api/approvals/{approval['id']}/decide",
        headers=PM,
        json={"decision": "approved", "comment": "Lock the confirmed metric."},
    )
    assert approved.status_code == 200, approved.text
    case_id = final["case"]["id"]
    after = client.post(
        f"/api/cases/{case_id}/messages",
        headers=REQ,
        json={"content": "Create the engineering tickets."},
    )
    assert after.status_code == 200, after.text
    body = after.json()
    assert len(body["tickets"]) >= 2
    assert all("PTP" in ticket["acceptance_criteria"] for ticket in body["tickets"])
    decisions = body["prds"][0]["decisions"]
    locked = [item for item in decisions if item["tag"] == "confirmed"]
    assumed = [item for item in decisions if item["tag"] == "assumption"]
    assert locked and all(item["locked"] is True and item["approver"] == "u_pm" for item in locked)
    assert assumed and all(item["locked"] is False for item in assumed)


def test_scenario3_reclassifies_as_config(client):
    config = SANDBOX_ROOT / "config.yaml"
    before = config.read_text()
    bundles = play(client, "requester-token", S3_OPEN, [S3_REPLY])
    first, final = bundles
    rows = audits(client, "requester-token", final["case"]["id"])
    signal_rows = [json.loads(row["output_json"]) for row in rows if row["kind"] == "signals"]
    assert signal_rows[0]["priors"]["config_ops"] > signal_rows[0]["priors"]["bug"]
    assert first["classifications"][0]["type"] == "bug"
    assert first["classifications"][0]["confidence"] < 0.75
    assert first["classifications"][0]["alternatives"]["config_ops"] >= 0.5
    assert first["classifications"][0]["would_change_if"]
    latest = final["latest_classification"]
    assert latest["type"] == "config_ops"
    assert latest["confidence"] >= 0.9
    assert "config.yaml#calling_window_end" in latest["evidence_refs"]
    assert "kb_trai_window" in latest["evidence_refs"]
    assert "fix-this" in latest["rationale"] or "wording" in latest["rationale"]
    names = tool_names(rows)
    for required in ("search_knowledge", "read_config", "read_logs", "reproduce_issue"):
        assert required in names
    assert "propose_patch" not in names
    approval = next(item for item in final["approvals"] if item["kind"] == "rule_change")
    assert approval["required_role"] == "admin"
    decided = client.post(
        f"/api/approvals/{approval['id']}/decide",
        headers=ADMIN,
        json={"decision": "approved", "comment": "Exception noted. Do not edit the file."},
    )
    assert decided.status_code == 200, decided.text
    assert config.read_text() == before
    assert 'calling_window_end: "19:00"' in config.read_text()


def test_scenario4_conflict_preserves_locked_decision(client):
    bundles = play(client, "requester-token", S4_OPEN, [])
    final = bundles[-1]
    rows = audits(client, "requester-token", final["case"]["id"])
    search = next(row for row in rows if row["tool_name"] == "search_knowledge")
    assert "Equal-authority conflict" in search["output_json"]
    assert "kb_ops_csv" in search["output_json"] and "kb_fin_csv" in search["output_json"]
    decision = final["prds"][0]["decisions"][0]
    assert decision["key"] == "export_basis"
    assert decision["value"] == "gross_separate"
    assert decision["locked"] is False
    assert len(final["prds"][0]["versions"]) == 1
    approval = next(item for item in final["approvals"] if item["kind"] == "prd")
    approved = client.post(
        f"/api/approvals/{approval['id']}/decide",
        headers=PM,
        json={"decision": "approved", "comment": "Ops layout stands until finance is resolved."},
    )
    assert approved.status_code == 200, approved.text
    conflicted = client.post(
        f"/api/cases/{final['case']['id']}/messages",
        headers=PM,
        json={"content": S4_FINANCE},
    )
    assert conflicted.status_code == 200, conflicted.text
    body = conflicted.json()
    assert len(body["prds"][0]["versions"]) == 1
    assert body["conflicts"][0]["status"] == "open"
    assert "gross" in body["conflicts"][0]["position_a"].lower()
    assert "net" in body["conflicts"][0]["position_b"].lower()
    assert body["conflicts"][0]["stakeholder_a"] and body["conflicts"][0]["stakeholder_b"]
    assert body["prds"][0]["decisions"][0]["value"] == "gross_separate"
    assert body["prds"][0]["decisions"][0]["locked"] is True
    assert "both" in body["messages"][-1]["content"].lower()
    notes = client.get("/api/notifications", headers=PM)
    assert notes.status_code == 200
    assert any(item["case_id"] == final["case"]["id"] for item in notes.json())


def test_scenario5_escalates_after_two_failed_patches(client):
    settlement = SANDBOX_ROOT / "collections_app" / "settlement.py"
    before = _file_hash(settlement)
    final = play(client, "requester-token", S5_OPEN, [])[-1]
    assert final["latest_classification"]["type"] == "bug"
    assert final["latest_classification"]["confidence"] >= 0.75
    assert final["case"]["status"] == "escalated"
    assert len(final["patches"]) == 2
    assert all(patch["test_passed"] is False for patch in final["patches"])
    assert "timedelta(hours=5)" in final["patches"][0]["diff_text"]
    assert "minutes=30" not in final["patches"][0]["diff_text"]
    assert "minutes=30" in final["patches"][1]["diff_text"]
    resolution = final["case"]["resolution"]
    assert "2026-03-16" in resolution and "2026-03-15" in resolution
    assert "tests_failed" in resolution
    assert final["patches"][0]["hypothesis"] in resolution
    assert final["patches"][1]["hypothesis"] in resolution
    assert _file_hash(settlement) == before


def test_correction_changes_evening_case(client):
    from app.db import session_scope
    from app.models import KnowledgeItem

    with session_scope() as session:
        session.add(
            KnowledgeItem(
                id="kb_corr_evening",
                kind="correction",
                title="Evening calling is policy",
                pattern="evening calling dialer limit",
                wrong_decision="feature",
                right_decision="config_ops",
                reason="Extending the calling window is a compliance policy change, not a feature.",
                authority_rank=30,
                effective_date="2026-01-01",
                owner="compliance",
            )
        )
        session.commit()
    final = play(client, "requester-token", EVENING_OPEN, [EVENING_REPLY])[-1]
    assert final["latest_classification"]["type"] == "config_ops"
    assert "kb_corr_evening" in final["latest_classification"]["rationale"]
    names = tool_names(audits(client, "requester-token", final["case"]["id"]))
    assert "propose_patch" not in names
    assert any(item["kind"] == "rule_change" for item in final["approvals"])
    rows = audits(client, "requester-token", final["case"]["id"])
    assert any("kb_corr_evening" in row["input_json"] for row in rows if row["kind"] == "llm_call")


def test_evening_without_correction_stays_feature(client):
    final = play(client, "requester-token", EVENING_OPEN, [EVENING_REPLY])[-1]
    assert final["latest_classification"]["type"] == "feature"
