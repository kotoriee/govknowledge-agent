from contextlib import closing
import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.security.access_store import AccessStore
from app.security.auth import (
    PERMISSION_AUDIT_READ_ALL,
    PERMISSION_AUDIT_READ_TENANT,
    PERMISSION_CHAT_USE,
    PERMISSION_KNOWLEDGE_INGEST,
    Principal,
    get_principal_for_token,
)


TOKENS = {
    "alice": "alice-token-with-at-least-32-characters",
    "bob": "bob-token-with-at-least-32-charactersxx",
    "auditor": "auditor-token-with-at-least-32-chars",
    "other_auditor": "other-auditor-token-at-least-32-chars",
    "knowledge_admin": "knowledge-admin-token-at-least-32-chars",
    "system_admin": "system-admin-token-with-at-least-32",
}


def _principal_config() -> str:
    rows = [
        ("alice", "tenant-a", "citizen"),
        ("bob", "tenant-a", "staff"),
        ("auditor", "tenant-a", "auditor"),
        ("other_auditor", "tenant-b", "auditor"),
        ("knowledge_admin", "tenant-a", "knowledge_admin"),
        ("system_admin", "platform", "system_admin"),
    ]
    return json.dumps(
        [
            {
                "user_id": user_id,
                "tenant_id": tenant_id,
                "role": role,
                "token_sha256": hashlib.sha256(TOKENS[user_id].encode()).hexdigest(),
            }
            for user_id, tenant_id, role in rows
        ]
    )


def _headers(user_id: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[user_id]}"}


@pytest.fixture()
def secured_client(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "auth_principals_json", _principal_config())
    monkeypatch.setattr(settings, "auth_db_path", str(tmp_path / "access.db"))
    return TestClient(app)


def test_role_permissions_are_explicit_and_default_deny():
    citizen = Principal.create("alice", "tenant-a", "citizen")
    auditor = Principal.create("auditor", "tenant-a", "auditor")
    system_admin = Principal.create("root", "platform", "system_admin")

    assert citizen.has_permission(PERMISSION_CHAT_USE)
    assert not citizen.has_permission(PERMISSION_KNOWLEDGE_INGEST)
    assert auditor.has_permission(PERMISSION_AUDIT_READ_TENANT)
    assert not auditor.has_permission(PERMISSION_CHAT_USE)
    assert system_admin.has_permission(PERMISSION_AUDIT_READ_ALL)
    assert not citizen.has_permission("unknown:permission")


def test_authentication_uses_token_digest_and_rejects_unknown_token():
    raw = _principal_config()

    principal = get_principal_for_token(TOKENS["alice"], raw)

    assert principal.user_id == "alice"
    assert TOKENS["alice"] not in raw
    with pytest.raises(ValueError):
        get_principal_for_token("unknown-token-with-at-least-32-characters", raw)


def test_store_enforces_owner_tenant_and_auditor_read_only(tmp_path):
    store = AccessStore(tmp_path / "access.db")
    alice = Principal.create("alice", "tenant-a", "citizen")
    bob = Principal.create("bob", "tenant-a", "staff")
    auditor = Principal.create("audit-a", "tenant-a", "auditor")
    other_auditor = Principal.create("audit-b", "tenant-b", "auditor")
    admin = Principal.create("root", "platform", "system_admin")
    session = store.create_session(alice)

    assert store.can_read_session(alice, session.thread_id)
    assert store.can_write_session(alice, session.thread_id)
    assert not store.can_read_session(bob, session.thread_id)
    assert not store.can_write_session(bob, session.thread_id)
    assert store.can_read_session(auditor, session.thread_id)
    assert not store.can_write_session(auditor, session.thread_id)
    assert not store.can_read_session(other_auditor, session.thread_id)
    assert store.can_read_session(admin, session.thread_id)
    assert not store.can_write_session(admin, session.thread_id)


def test_audit_events_are_append_only(tmp_path):
    path = tmp_path / "access.db"
    store = AccessStore(path)
    principal = Principal.create("alice", "tenant-a", "citizen")
    store.record_event(principal, "session.create", "session", "abc", "allowed")

    with closing(sqlite3.connect(path)) as connection:
        with connection:
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute("UPDATE audit_events SET outcome = 'changed'")
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute("DELETE FROM audit_events")


def test_chat_requires_auth_and_server_creates_owned_thread(secured_client, monkeypatch):
    monkeypatch.setattr(
        "app.api.chat.process_chat",
        lambda *_args: {
            "answer": "回答",
            "status": "grounded",
            "citations": [],
            "trace": {
                "retrieved_count": 0,
                "reranked_count": 0,
                "retrieved_doc_ids": [],
                "attempt_count": 0,
                "latency_ms": 1,
            },
        },
    )

    unauthenticated = secured_client.post("/api/v1/chat", json={"question": "问题"})
    created = secured_client.post(
        "/api/v1/chat", json={"question": "问题"}, headers=_headers("alice")
    )

    assert unauthenticated.status_code == 401
    assert created.status_code == 200
    thread_id = created.json()["thread_id"]
    assert thread_id
    assert thread_id != "default"

    owner_retry = secured_client.post(
        "/api/v1/chat",
        json={"thread_id": thread_id, "question": "继续"},
        headers=_headers("alice"),
    )
    bob_retry = secured_client.post(
        "/api/v1/chat",
        json={"thread_id": thread_id, "question": "越权"},
        headers=_headers("bob"),
    )
    assert owner_retry.status_code == 200
    assert bob_retry.status_code == 404


def test_session_history_is_owner_or_same_tenant_auditor_only(
    secured_client, monkeypatch
):
    monkeypatch.setattr(
        "app.api.chat.process_chat",
        lambda *_args: {
            "answer": "回答",
            "status": "grounded",
            "citations": [],
            "trace": {"retrieved_count": 0, "reranked_count": 0},
        },
    )
    monkeypatch.setattr(
        "app.api.chat.get_session_history",
        lambda _thread_id: [{"role": "user", "content": "问题"}],
    )
    created = secured_client.post(
        "/api/v1/chat", json={"question": "问题"}, headers=_headers("alice")
    )
    thread_id = created.json()["thread_id"]

    assert (
        secured_client.get(
            f"/api/v1/sessions/{thread_id}", headers=_headers("alice")
        ).status_code
        == 200
    )
    assert (
        secured_client.get(
            f"/api/v1/sessions/{thread_id}", headers=_headers("bob")
        ).status_code
        == 404
    )
    assert (
        secured_client.get(
            f"/api/v1/sessions/{thread_id}", headers=_headers("auditor")
        ).status_code
        == 200
    )
    assert (
        secured_client.get(
            f"/api/v1/sessions/{thread_id}", headers=_headers("other_auditor")
        ).status_code
        == 404
    )


def test_control_plane_permissions_are_separated(secured_client, monkeypatch):
    monkeypatch.setattr(
        "app.api.ingest.run_ingest",
        lambda: {
            "status": "ok",
            "chunks_added": 1,
            "chunks_skipped": 0,
            "total_chunks": 1,
        },
    )
    monkeypatch.setattr("app.services.evaluation.run_evaluation", lambda: {"ok": True})

    assert secured_client.post("/api/v1/ingest").status_code == 401
    assert (
        secured_client.post("/api/v1/ingest", headers=_headers("alice")).status_code
        == 403
    )
    assert (
        secured_client.post(
            "/api/v1/ingest", headers=_headers("knowledge_admin")
        ).status_code
        == 200
    )
    assert (
        secured_client.post(
            "/api/v1/evaluate", headers=_headers("knowledge_admin")
        ).status_code
        == 403
    )
    assert (
        secured_client.post(
            "/api/v1/evaluate", headers=_headers("system_admin")
        ).status_code
        == 200
    )


def test_audit_is_tenant_scoped_and_contains_no_question_text(
    secured_client, monkeypatch
):
    monkeypatch.setattr(
        "app.api.chat.process_chat",
        lambda *_args: {
            "answer": "answer-secret",
            "status": "grounded",
            "citations": [],
            "trace": {"retrieved_count": 0, "reranked_count": 0},
        },
    )
    secured_client.post(
        "/api/v1/chat",
        json={"question": "question-secret"},
        headers=_headers("alice"),
    )

    tenant_events = secured_client.get(
        "/api/v1/audit/events", headers=_headers("auditor")
    )
    other_tenant_events = secured_client.get(
        "/api/v1/audit/events", headers=_headers("other_auditor")
    )

    assert tenant_events.status_code == 200
    serialized = json.dumps(tenant_events.json())
    assert "question-secret" not in serialized
    assert "answer-secret" not in serialized
    assert len(tenant_events.json()["events"]) >= 1
    assert other_tenant_events.status_code == 200
    assert other_tenant_events.json()["events"] == []


def test_input_bounds_reject_oversized_question(secured_client):
    response = secured_client.post(
        "/api/v1/chat",
        json={"question": "x" * 4001},
        headers=_headers("alice"),
    )

    assert response.status_code == 422


def test_client_cannot_supply_identity_or_tenant(secured_client):
    response = secured_client.post(
        "/api/v1/chat",
        json={"question": "问题", "tenant_id": "tenant-b", "owner_id": "bob"},
        headers=_headers("alice"),
    )

    assert response.status_code == 422
