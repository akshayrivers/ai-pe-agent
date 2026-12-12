from __future__ import annotations

REQUIRED = {
    "bug": ["expected_behavior", "actual_behavior", "scope_who"],
    "feature": ["business_problem", "affected_users", "success_metric"],
    "enhancement": ["business_problem", "affected_users", "success_metric"],
    "config_ops": ["module", "exact_constraint"],
    "duplicate": [],
}
PRIORITY = [
    "success_metric",
    "exact_constraint",
    "expected_behavior",
    "actual_behavior",
    "business_problem",
    "affected_users",
    "scope_who",
    "module",
]
MARGIN = 0.15


def filled(facts: dict[str, dict], slot: str) -> bool:
    fact = facts.get(slot)
    if not fact:
        return False
    if fact.get("status") == "contradicted":
        return False
    return bool(str(fact.get("value", "")).strip())


def required_filled(type_: str, facts: dict[str, dict]) -> bool:
    return all(filled(facts, slot) for slot in REQUIRED.get(type_, []))


def select_slot(scores: dict[str, float], facts: dict[str, dict], asked: list[str]) -> str | None:
    ranked = sorted(scores, key=lambda name: scores.get(name, 0.0), reverse=True)
    if not ranked:
        return None
    leader = ranked[0]
    runner = ranked[1] if len(ranked) > 1 else None
    close = runner is not None and (scores.get(leader, 0.0) - scores.get(runner, 0.0)) <= MARGIN

    def available(slot: str) -> bool:
        return slot not in asked and not filled(facts, slot)

    if close and runner:
        discriminating = set(REQUIRED.get(leader, [])).symmetric_difference(set(REQUIRED.get(runner, [])))
        for slot in PRIORITY:
            if slot in discriminating and available(slot):
                return slot
    for slot in PRIORITY:
        if slot in REQUIRED.get(leader, []) and available(slot):
            return slot
    return None
