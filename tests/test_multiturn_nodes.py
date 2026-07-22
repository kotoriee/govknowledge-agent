from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from app.graph import nodes


def test_route_query_carries_previous_topic_into_follow_up():
    state = {
        "question": "那需要哪些材料？",
        "messages": [
            HumanMessage(content="办理营业执照有什么条件？"),
            AIMessage(content="需要满足登记条件。"),
            HumanMessage(content="那需要哪些材料？"),
        ],
    }

    result = nodes.route_query(state)

    assert "办理营业执照有什么条件" in result["question"]
    assert "那需要哪些材料" in result["question"]


def test_generate_answer_appends_assistant_message(monkeypatch):
    monkeypatch.setattr(
        nodes,
        "_get_llm",
        lambda: SimpleNamespace(
            invoke=lambda _prompt: SimpleNamespace(
                content="需要申请表。[来源：文档#doc-0000]"
            )
        ),
    )
    state = {
        "question": "需要什么？",
        "retrieved_docs": [
            {
                "title": "文档",
                "chunk_id": "doc-0000",
                "content": "需要申请表。",
            }
        ],
    }

    result = nodes.generate_answer(state)

    assert isinstance(result["messages"][0], AIMessage)
    assert result["messages"][0].content == result["answer"]
