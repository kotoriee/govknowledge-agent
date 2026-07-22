from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from app.services import chat_service


def test_process_chat_maps_graph_result(monkeypatch):
    graph = SimpleNamespace(
        invoke=lambda *_args, **_kwargs: {
            "answer": "回答",
            "status": "grounded",
            "citations": [{"doc_id": "doc"}],
            "retrieved_docs": [
                {"chunk_id": "a"},
                {"chunk_id": "b", "rerank_score": 0.9},
            ],
            "attempt_count": 1,
        }
    )
    monkeypatch.setattr(chat_service, "get_graph", lambda: graph)

    result = chat_service.process_chat("thread", "问题")

    assert result["status"] == "grounded"
    assert result["trace"]["retrieved_count"] == 2
    assert result["trace"]["reranked_count"] == 1
    assert result["trace"]["retrieved_doc_ids"] == ["", ""]


def test_process_chat_converts_graph_exception_to_error(monkeypatch):
    graph = SimpleNamespace(
        invoke=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    monkeypatch.setattr(chat_service, "get_graph", lambda: graph)

    result = chat_service.process_chat("thread", "问题")

    assert result["status"] == "error"
    assert result["citations"] == []


def test_get_session_history_maps_message_roles(monkeypatch):
    graph = SimpleNamespace(
        get_state=lambda _config: SimpleNamespace(
            values={
                "messages": [HumanMessage(content="问"), AIMessage(content="答")]
            }
        )
    )
    monkeypatch.setattr("app.graph.builder.get_graph", lambda: graph)

    history = chat_service.get_session_history("thread")

    assert history == [
        {"role": "user", "content": "问"},
        {"role": "assistant", "content": "答"},
    ]


def test_get_session_history_returns_empty_on_failure(monkeypatch):
    graph = SimpleNamespace(
        get_state=lambda _config: (_ for _ in ()).throw(RuntimeError("boom"))
    )
    monkeypatch.setattr("app.graph.builder.get_graph", lambda: graph)

    assert chat_service.get_session_history("thread") == []
