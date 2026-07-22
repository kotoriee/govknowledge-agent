from types import SimpleNamespace

from app.graph.builder import _verify_router, build_graph


def test_graph_builds():
    graph = build_graph()
    assert graph is not None


def test_graph_initial_state(monkeypatch):
    monkeypatch.setattr(
        "app.graph.nodes.search_knowledge_base",
        lambda *_args, **_kwargs: {
            "results": [
                {
                    "chunk_id": "doc-0000",
                    "doc_id": "doc",
                    "title": "文档",
                    "content": "测试内容",
                    "score": 0.9,
                }
            ]
        },
    )
    monkeypatch.setattr(
        "app.graph.nodes._get_llm",
        lambda: SimpleNamespace(
            invoke=lambda _prompt: SimpleNamespace(
                content="测试回答 [来源：文档#doc-0000]"
            )
        ),
    )
    graph = build_graph()
    result = graph.invoke(
        {"question": "test", "thread_id": "test-session", "category": None},
        {"configurable": {"thread_id": "test-session"}},
    )
    assert "status" in result


def test_citation_failure_routes_to_one_generation_retry():
    assert _verify_router({"status": "needs_retry"}) == "generate_answer"
