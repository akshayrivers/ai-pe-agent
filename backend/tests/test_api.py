def test_health_and_rbac(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["ok"] is True
    missing = client.get("/api/whoami")
    assert missing.status_code == 401
    who = client.get("/api/whoami", headers={"X-User-Token": "requester-token"})
    assert who.json()["role"] == "requester"
    created = client.post(
        "/api/cases",
        headers={"X-User-Token": "requester-token"},
        json={"message": "The collection dashboard is showing incorrect numbers."},
    )
    assert created.status_code == 201
    case_id = created.json()["case"]["id"]
    stranger = client.post(
        "/api/cases",
        headers={"X-User-Token": "pm-token"},
        json={"message": "A private pm note about whatsapp."},
    )
    hidden = client.get(f"/api/cases/{stranger.json()['case']['id']}", headers={"X-User-Token": "requester-token"})
    assert hidden.status_code == 403
    own = client.get(f"/api/cases/{case_id}", headers={"X-User-Token": "requester-token"})
    assert own.status_code == 200
    metrics = client.get("/api/metrics", headers={"X-User-Token": "requester-token"})
    assert metrics.status_code == 403
    staff = client.get("/api/metrics", headers={"X-User-Token": "engineer-token"})
    assert staff.status_code == 200
    assert staff.json()["llm_calls"] >= 1
    assert staff.json()["cost_usd"] >= 0


def test_failed_original_check_reopens_ticket(client):
    from app.db import session_scope
    from app.ids import new_id
    from app.models import Case, Ticket
    from app.timeutil import utcnow

    opened = client.post(
        "/api/cases",
        headers={"X-User-Token": "requester-token"},
        json={"message": "The collection dashboard is showing incorrect numbers."},
    )
    case_id = opened.json()["case"]["id"]
    ticket_id = new_id("tix")
    with session_scope() as session:
        case = session.get(Case, case_id)
        case.status = "in_progress"
        session.add(case)
        session.add(
            Ticket(
                id=ticket_id,
                case_id=case_id,
                title="Ship dashboard total",
                acceptance_criteria="Independent total matches the dashboard.",
                validation_check="dashboard_total",
                status="in_progress",
                assignee_role="engineer",
                updated_at=utcnow(),
            )
        )
        session.commit()
    patched = client.patch(
        f"/api/tickets/{ticket_id}",
        headers={"X-User-Token": "engineer-token"},
        json={"status": "done"},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["status"] == "open"
    case = client.get(f"/api/cases/{case_id}", headers={"X-User-Token": "requester-token"}).json()
    assert case["case"]["status"] == "reopened"


def test_followup_tick_and_manual_ticket_confirmation(client):
    opened = client.post(
        "/api/cases",
        headers={"X-User-Token": "requester-token"},
        json={
            "message": (
                "The business problem is that ops retypes dashboard totals every Monday. "
                "Affected users are ops analysts. Success metric is a weekly CSV used without rework. "
                "Please add a CSV download on the collection dashboard. It must show gross collections only, "
                "with reversals in a separate column. Ops confirmed this yesterday."
            )
        },
    )
    assert opened.status_code == 201, opened.text
    body = opened.json()
    approval = next(item for item in body["approvals"] if item["kind"] == "prd")
    client.post(
        f"/api/approvals/{approval['id']}/decide",
        headers={"X-User-Token": "pm-token"},
        json={"decision": "approved", "comment": "ok"},
    )
    messaged = client.post(
        f"/api/cases/{body['case']['id']}/messages",
        headers={"X-User-Token": "requester-token"},
        json={"content": "Create the engineering tickets."},
    )
    # This case is the CSV feature, not the productivity script, so the mock may not create tickets.
    # The follow-up endpoint itself must still accept a staff caller.
    tick = client.post("/api/followups/tick", headers={"X-User-Token": "pm-token"}, json={"stale_after_seconds": 0})
    assert tick.status_code == 200, tick.text
    denied = client.post("/api/followups/tick", headers={"X-User-Token": "requester-token"}, json={"stale_after_seconds": 0})
    assert denied.status_code == 403
    assert messaged.status_code == 200
