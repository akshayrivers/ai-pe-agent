from __future__ import annotations


def prereq_error(tool: str, args: dict, view: dict) -> str | None:
    if tool == "propose_patch":
        if view.get("type") in {"config_ops", "feature", "enhancement", "duplicate"}:
            return "config_ops, features, and duplicates are not code patches"
        missing = [name for name in ("reproduce_issue", "read_logs", "read_code") if name not in view.get("tools_ok", [])]
        if missing:
            return "missing prerequisites: " + ", ".join(missing)
        if view.get("failed_patches", 0) >= 2:
            return "Two patches already failed. Call escalate."
        if view.get("latest_patch_status") == "proposed":
            return "run_tests on the current patch before proposing another"
    if tool == "escalate" and view.get("failed_patches", 0) == 1:
        return "Revise the hypothesis and run tests once more before escalating."
    if tool == "run_tests" and not view.get("has_patch") and not args.get("patch_id"):
        return "no patch"
    if tool == "create_pr_record" and not view.get("latest_patch_passed"):
        return "latest patch has not passed tests"
    if tool == "create_tickets" and view.get("prd_status") != "approved":
        return "PRD is not approved"
    if tool == "request_approval" and args.get("kind") == "patch" and not view.get("latest_patch_passed"):
        return "run_tests must pass before a patch approval"
    if tool == "request_approval" and args.get("kind") == "rule_change":
        if "read_config" not in view.get("tools_ok", []) or "search_knowledge" not in view.get("tools_ok", []):
            return "rule_change requires read_config and search_knowledge"
    if tool == "update_prd" and view.get("locked_change"):
        return "locked decision; call record_conflict"
    if tool == "update_prd" and view.get("open_conflict"):
        return "resolve the open conflict before a new PRD version"
    if tool in {"draft_prd", "update_prd"} and view.get("assumption_locked"):
        return "assumptions cannot be locked"
    return None
