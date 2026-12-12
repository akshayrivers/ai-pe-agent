from app.agent.questions import select_slot


def test_bug_leader_asks_expected_behavior():
    scores = {"bug": 0.58, "feature": 0.12, "enhancement": 0.05, "config_ops": 0.08, "duplicate": 0.22}
    slot = select_slot(scores, {}, [])
    assert slot == "expected_behavior"


def test_feature_asks_success_metric_first():
    scores = {"bug": 0.05, "feature": 0.62, "enhancement": 0.48, "config_ops": 0.05, "duplicate": 0.05}
    slot = select_slot(scores, {}, [])
    assert slot == "success_metric"


def test_does_not_return_a_filled_slot():
    scores = {"bug": 0.9, "feature": 0.1, "enhancement": 0.05, "config_ops": 0.05, "duplicate": 0.05}
    facts = {"expected_behavior": {"value": "1650", "status": "confirmed"}}
    slot = select_slot(scores, facts, [])
    assert slot == "actual_behavior"


def test_close_bug_and_config_asks_exact_constraint():
    scores = {"bug": 0.62, "feature": 0.05, "enhancement": 0.05, "config_ops": 0.55, "duplicate": 0.05}
    slot = select_slot(scores, {}, [])
    assert slot == "exact_constraint"
