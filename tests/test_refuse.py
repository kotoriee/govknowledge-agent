from app.graph.nodes import refuse_or_retry


def test_refuse_returns_safe_message():
    state = {"status": "refused"}
    result = refuse_or_retry(state)
    assert result["status"] == "refused"
    assert "知识库中没有足够的信息" in result["answer"]


def test_retry_triggers_on_needs_retry():
    state = {"status": "needs_retry"}
    result = refuse_or_retry(state)
    assert result["status"] == "refused"
