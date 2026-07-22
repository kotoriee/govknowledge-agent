from app.graph.nodes import grade_evidence


def test_grade_evidence_accepts_high_relevance_score():
    state = {
        "retrieved_docs": [{"score": 0.8}],
        "attempt_count": 0,
    }

    result = grade_evidence(state)

    assert result["status"] == "sufficient_evidence"


def test_grade_evidence_does_not_accept_low_relevance(monkeypatch):
    monkeypatch.setattr("app.graph.nodes._get_llm", lambda: (_ for _ in ()).throw(RuntimeError()))
    state = {
        "retrieved_docs": [{"score": 0.1}],
        "attempt_count": 0,
    }

    result = grade_evidence(state)

    assert result["status"] == "refused"
