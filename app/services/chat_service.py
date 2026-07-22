import time

from langchain_core.messages import HumanMessage, AIMessage

from app.graph.builder import get_graph
from app.config import settings


def process_chat(thread_id: str, question: str, category: str = None) -> dict:
    graph = get_graph()
    config = {"configurable": {"thread_id": thread_id}}

    start = time.time()
    try:
        result = graph.invoke(
            {
                "question": question,
                "thread_id": thread_id,
                "category": category,
                "messages": [HumanMessage(content=question)],
            },
            config=config,
        )
    except Exception as e:
        latency = int((time.time() - start) * 1000)
        return {
            "answer": "系统处理出错，请稍后重试。",
            "status": "error",
            "citations": [],
            "trace": {"retrieved_count": 0, "reranked_count": 0, "retrieved_doc_ids": [], "attempt_count": 0, "latency_ms": latency},
        }

    latency = int((time.time() - start) * 1000)
    docs = result.get("retrieved_docs", [])
    return {
        "answer": result.get("answer", ""),
        "status": result.get("status", "error"),
        "citations": result.get("citations", []),
        "trace": {
            "retrieved_count": len(docs),
            "reranked_count": len([d for d in docs if "rerank_score" in d]),
            "retrieved_doc_ids": [d.get("doc_id", "") for d in docs],
            "attempt_count": result.get("attempt_count", 0),
            "latency_ms": latency,
        },
    }


def get_session_history(thread_id: str) -> list[dict]:
    from app.graph.builder import get_graph
    graph = get_graph()
    config = {"configurable": {"thread_id": thread_id}}
    try:
        state = graph.get_state(config)
        messages = []
        for m in state.values.get("messages", []):
            role = "user" if isinstance(m, HumanMessage) else "assistant"
            messages.append({"role": role, "content": m.content})
        return messages
    except Exception:
        return []
