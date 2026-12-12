from app.agent.signals import analyze

S3 = "The system is not allowing agents to call customers after 7 PM. Please fix this."


def test_scenario3_signal_leans_config_not_bug():
    result = analyze(S3, [])
    assert result["priors"]["config_ops"] > result["priors"]["bug"]
    assert "7 PM" in " ".join(result["entities"]["times"]) or any("7" in item for item in result["entities"]["times"])


def test_agent_module_does_not_match_agents():
    result = analyze("All collection agents need help", [])
    assert "agent" not in result["entities"]["modules"]


def test_dashboard_bug_words():
    result = analyze("The collection dashboard is showing incorrect numbers.", [])
    assert result["priors"]["bug"] > result["priors"]["feature"]
    assert result["entities"]["modules"] == ["dashboard"]


def test_duplicate_candidate_from_corpus():
    corpus = [{"id": "doc1", "title": "partial payment double count", "body": "partial payment double count allocations"}]
    result = analyze("partial payment double count allocations", corpus)
    assert result["duplicate_candidates"]
    assert result["duplicate_candidates"][0]["id"] == "doc1"
