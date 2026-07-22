import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.security.access_store import get_access_store
from app.security.auth import Principal, get_current_principal


client = TestClient(app)
principal = Principal.create("api-test-admin", "tenant-test", "knowledge_admin")


@pytest.fixture(autouse=True)
def authenticated_api(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "auth_db_path", str(tmp_path / "access.db"))
    app.dependency_overrides[get_current_principal] = lambda: principal
    yield
    app.dependency_overrides.clear()


def test_health_endpoint(monkeypatch):
    class FakeStore:
        def get_stats(self):
            return {"total_chunks": 12}

    monkeypatch.setattr("app.api.health.VectorStoreManager", FakeStore)
    monkeypatch.setattr("app.api.health.rerank_enabled", lambda: False)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "chunks_count": 12,
        "rerank_enabled": False,
    }


def test_chat_endpoint_serializes_grounded_response(monkeypatch):
    monkeypatch.setattr(
        "app.api.chat.process_chat",
        lambda *_args: {
            "answer": "回答",
            "status": "grounded",
            "citations": [
                {"doc_id": "doc", "chunk_id": "doc-0000", "title": "文档"}
            ],
            "trace": {
                "retrieved_count": 5,
                "reranked_count": 4,
                "attempt_count": 0,
                "latency_ms": 1,
            },
        },
    )

    response = client.post("/api/v1/chat", json={"question": "问题"})

    assert response.status_code == 200
    assert response.json()["thread_id"] != "default"
    assert response.json()["citations"][0]["chunk_id"] == "doc-0000"


def test_ingest_and_documents_endpoints(monkeypatch):
    monkeypatch.setattr(
        "app.api.ingest.run_ingest",
        lambda: {
            "status": "ok",
            "chunks_added": 12,
            "chunks_skipped": 0,
            "total_chunks": 12,
        },
    )
    monkeypatch.setattr(
        "app.api.health.get_document_list",
        lambda: {"documents": [], "total": 0},
    )

    ingest_response = client.post("/api/v1/ingest")
    documents_response = client.get("/api/v1/documents")

    assert ingest_response.status_code == 200
    assert ingest_response.json()["total_chunks"] == 12
    assert documents_response.status_code == 200
    assert documents_response.json() == {"documents": [], "total": 0}


def test_session_endpoint(monkeypatch):
    monkeypatch.setattr(
        "app.api.chat.get_session_history",
        lambda _thread_id: [{"role": "user", "content": "问题"}],
    )
    session = get_access_store().create_session(principal)

    response = client.get(f"/api/v1/sessions/{session.thread_id}")

    assert response.status_code == 200
    assert response.json()["messages"] == [{"role": "user", "content": "问题"}]
