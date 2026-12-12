from app.agent.policy_rules import prereq_error


def test_patch_blocked_for_config_ops():
    message = prereq_error("propose_patch", {}, {"type": "config_ops", "tools_ok": [], "failed_patches": 0})
    assert "not code patches" in message


def test_patch_requires_investigation_tools():
    message = prereq_error(
        "propose_patch",
        {},
        {"type": "bug", "tools_ok": ["reproduce_issue"], "failed_patches": 0},
    )
    assert "read_logs" in message and "read_code" in message


def test_second_failure_blocks_another_patch():
    message = prereq_error(
        "propose_patch",
        {},
        {"type": "bug", "tools_ok": ["reproduce_issue", "read_logs", "read_code"], "failed_patches": 2},
    )
    assert "escalate" in message


def test_escalate_after_one_failure_is_refused():
    message = prereq_error("escalate", {}, {"failed_patches": 1})
    assert "once more" in message


def test_assumptions_cannot_be_locked():
    message = prereq_error("draft_prd", {}, {"assumption_locked": True})
    assert message == "assumptions cannot be locked"
