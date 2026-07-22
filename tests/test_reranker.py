from types import SimpleNamespace

from app.rag import reranker


def test_rerank_disabled_preserves_order(monkeypatch):
    monkeypatch.setattr(reranker.settings, "rerank_enabled", False)
    candidates = [{"content": "a"}, {"content": "b"}]

    assert reranker.rerank("q", candidates, top_n=1) == [{"content": "a"}]


def test_rerank_sorts_model_scores(monkeypatch):
    monkeypatch.setattr(reranker.settings, "rerank_enabled", True)
    monkeypatch.setattr(
        reranker,
        "_get_reranker",
        lambda: SimpleNamespace(predict=lambda _pairs: [0.1, 0.9]),
    )
    candidates = [{"content": "a"}, {"content": "b"}]

    result = reranker.rerank("q", candidates, top_n=1)

    assert result[0]["content"] == "b"
    assert result[0]["rerank_score"] == 0.9


def test_rerank_empty_candidates():
    assert reranker.rerank("q", []) == []
