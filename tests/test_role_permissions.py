"""Executable acceptance tests for every RBAC role and protected API."""

from __future__ import annotations

import hashlib
import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.security.auth import (
    PERMISSION_AUDIT_READ_ALL,
    PERMISSION_AUDIT_READ_TENANT,
    PERMISSION_CHAT_USE,
    PERMISSION_DOCUMENTS_READ,
    PERMISSION_EVALUATION_RUN,
    PERMISSION_KNOWLEDGE_INGEST,
    PERMISSION_SESSION_READ_ALL,
    PERMISSION_SESSION_READ_OWN,
    PERMISSION_SESSION_READ_TENANT,
    ROLE_PERMISSIONS,
)


ROLE_USERS = {
    "citizen": ("citizen-a", "tenant-a"),
    "staff": ("staff-a", "tenant-a"),
    "knowledge_admin": ("knowledge-a", "tenant-a"),
    "auditor": ("auditor-a", "tenant-a"),
    "system_admin": ("system-root", "platform"),
    "auditor_other_tenant": ("auditor-b", "tenant-b"),
}
TOKENS = {
    name: f"test-only-{name}-token-with-more-than-32-characters"
    for name in ROLE_USERS
}


def _principal_config() -> str:
    rows = []
    for name, (user_id, tenant_id) in ROLE_USERS.items():
        role = "auditor" if name == "auditor_other_tenant" else name
        rows.append(
            {
                "user_id": user_id,
                "tenant_id": tenant_id,
                "role": role,
                "token_sha256": hashlib.sha256(TOKENS[name].encode()).hexdigest(),
            }
        )
    return json.dumps(rows)


def _headers(role: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKENS[role]}"}


def _chat_result() -> dict:
    return {
        "answer": "有依据的回答",
        "status": "grounded",
        "citations": [],
        "trace": {
            "retrieved_count": 0,
            "reranked_count": 0,
            "retrieved_doc_ids": [],
            "attempt_count": 0,
            "latency_ms": 1,
        },
    }


@pytest.fixture()
def role_client(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "auth_principals_json", _principal_config())
    monkeypatch.setattr(settings, "auth_db_path", str(tmp_path / "access.db"))
    monkeypatch.setattr("app.api.chat.process_chat", lambda *_args: _chat_result())
    monkeypatch.setattr(
        "app.api.chat.get_session_history",
        lambda _thread_id: [{"role": "user", "content": "测试问题"}],
    )
    monkeypatch.setattr(
        "app.api.ingest.run_ingest",
        lambda: {
            "status": "ok",
            "chunks_added": 1,
            "chunks_skipped": 0,
            "total_chunks": 1,
        },
    )
    monkeypatch.setattr(
        "app.api.health.get_document_list",
        lambda: {"documents": [], "total": 0},
    )
    monkeypatch.setattr(
        "app.services.evaluation.run_evaluation", lambda: {"status": "ok"}
    )
    return TestClient(app)


def test_role_permission_sets_are_exact_and_do_not_implicitly_inherit():
    expected = {
        "citizen": {
            PERMISSION_CHAT_USE,
            PERMISSION_SESSION_READ_OWN,
        },
        "staff": {
            PERMISSION_CHAT_USE,
            PERMISSION_SESSION_READ_OWN,
            PERMISSION_DOCUMENTS_READ,
        },
        "knowledge_admin": {
            PERMISSION_CHAT_USE,
            PERMISSION_SESSION_READ_OWN,
            PERMISSION_DOCUMENTS_READ,
            PERMISSION_KNOWLEDGE_INGEST,
        },
        "auditor": {
            PERMISSION_DOCUMENTS_READ,
            PERMISSION_SESSION_READ_TENANT,
            PERMISSION_AUDIT_READ_TENANT,
        },
        "system_admin": {
            PERMISSION_DOCUMENTS_READ,
            PERMISSION_EVALUATION_RUN,
            PERMISSION_SESSION_READ_ALL,
            PERMISSION_AUDIT_READ_ALL,
        },
    }

    assert set(ROLE_PERMISSIONS) == set(expected)
    for role, permissions in expected.items():
        assert ROLE_PERMISSIONS[role] == frozenset(permissions)


ROLE_ENDPOINT_MATRIX = [
    # role, chat, documents, ingest, evaluate, audit
    ("citizen", 200, 403, 403, 403, 403),
    ("staff", 200, 200, 403, 403, 403),
    ("knowledge_admin", 200, 200, 200, 403, 403),
    ("auditor", 403, 200, 403, 403, 200),
    ("system_admin", 403, 200, 403, 200, 200),
]


@pytest.mark.parametrize(
    ("role", "chat_status", "documents_status", "ingest_status", "eval_status", "audit_status"),
    ROLE_ENDPOINT_MATRIX,
)
def test_each_role_matches_the_api_permission_matrix(
    role_client,
    role,
    chat_status,
    documents_status,
    ingest_status,
    eval_status,
    audit_status,
):
    headers = _headers(role)

    responses = {
        "chat": role_client.post(
            "/api/v1/chat", json={"question": "测试问题"}, headers=headers
        ),
        "documents": role_client.get("/api/v1/documents", headers=headers),
        "ingest": role_client.post("/api/v1/ingest", headers=headers),
        "evaluate": role_client.post("/api/v1/evaluate", headers=headers),
        "audit": role_client.get("/api/v1/audit/events", headers=headers),
    }

    assert responses["chat"].status_code == chat_status
    assert responses["documents"].status_code == documents_status
    assert responses["ingest"].status_code == ingest_status
    assert responses["evaluate"].status_code == eval_status
    assert responses["audit"].status_code == audit_status


@pytest.mark.parametrize(
    ("method", "path", "json_body"),
    [
        ("POST", "/api/v1/chat", {"question": "测试问题"}),
        ("GET", "/api/v1/documents", None),
        ("POST", "/api/v1/ingest", None),
        ("POST", "/api/v1/evaluate", None),
        ("GET", "/api/v1/audit/events", None),
        ("GET", f"/api/v1/sessions/{'0' * 32}", None),
    ],
)
def test_anonymous_user_is_rejected_by_every_business_endpoint(
    role_client, method, path, json_body
):
    response = role_client.request(method, path, json=json_body)

    assert response.status_code == 401


def test_session_owner_can_read_and_continue_own_session(role_client):
    created = role_client.post(
        "/api/v1/chat",
        json={"question": "首次问题"},
        headers=_headers("citizen"),
    )
    thread_id = created.json()["thread_id"]

    history = role_client.get(
        f"/api/v1/sessions/{thread_id}", headers=_headers("citizen")
    )
    continued = role_client.post(
        "/api/v1/chat",
        json={"thread_id": thread_id, "question": "继续提问"},
        headers=_headers("citizen"),
    )

    assert history.status_code == 200
    assert continued.status_code == 200


@pytest.mark.parametrize("role", ["staff", "knowledge_admin"])
def test_same_tenant_non_owner_cannot_read_or_modify_session(role_client, role):
    created = role_client.post(
        "/api/v1/chat",
        json={"question": "所有者问题"},
        headers=_headers("citizen"),
    )
    thread_id = created.json()["thread_id"]

    history = role_client.get(
        f"/api/v1/sessions/{thread_id}", headers=_headers(role)
    )
    write = role_client.post(
        "/api/v1/chat",
        json={"thread_id": thread_id, "question": "越权追加"},
        headers=_headers(role),
    )

    assert history.status_code == 404
    assert write.status_code == 404


def test_auditor_can_read_same_tenant_session_but_cannot_modify_it(role_client):
    created = role_client.post(
        "/api/v1/chat",
        json={"question": "所有者问题"},
        headers=_headers("citizen"),
    )
    thread_id = created.json()["thread_id"]

    history = role_client.get(
        f"/api/v1/sessions/{thread_id}", headers=_headers("auditor")
    )
    write = role_client.post(
        "/api/v1/chat",
        json={"thread_id": thread_id, "question": "审计员追加"},
        headers=_headers("auditor"),
    )

    assert history.status_code == 200
    assert write.status_code == 403


def test_other_tenant_auditor_cannot_observe_session_existence(role_client):
    created = role_client.post(
        "/api/v1/chat",
        json={"question": "租户 A 问题"},
        headers=_headers("citizen"),
    )
    thread_id = created.json()["thread_id"]

    response = role_client.get(
        f"/api/v1/sessions/{thread_id}",
        headers=_headers("auditor_other_tenant"),
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Session not found"}


def test_system_admin_can_read_but_cannot_write_user_session(role_client):
    created = role_client.post(
        "/api/v1/chat",
        json={"question": "用户问题"},
        headers=_headers("citizen"),
    )
    thread_id = created.json()["thread_id"]

    history = role_client.get(
        f"/api/v1/sessions/{thread_id}", headers=_headers("system_admin")
    )
    write = role_client.post(
        "/api/v1/chat",
        json={"thread_id": thread_id, "question": "管理员追加"},
        headers=_headers("system_admin"),
    )

    assert history.status_code == 200
    assert write.status_code == 403


@pytest.mark.parametrize(
    ("role", "endpoint", "service_path"),
    [
        ("citizen", "/api/v1/ingest", "app.api.ingest.run_ingest"),
        ("staff", "/api/v1/ingest", "app.api.ingest.run_ingest"),
        (
            "knowledge_admin",
            "/api/v1/evaluate",
            "app.services.evaluation.run_evaluation",
        ),
        ("auditor", "/api/v1/evaluate", "app.services.evaluation.run_evaluation"),
    ],
)
def test_denied_control_plane_request_never_calls_expensive_service(
    role_client, monkeypatch, role, endpoint, service_path
):
    service = Mock(side_effect=AssertionError("denied service must not run"))
    monkeypatch.setattr(service_path, service)

    response = role_client.post(endpoint, headers=_headers(role))

    assert response.status_code == 403
    service.assert_not_called()


def test_auditor_only_sees_audit_events_from_own_tenant(role_client):
    role_client.get("/api/v1/documents", headers=_headers("staff"))
    role_client.get(
        "/api/v1/documents", headers=_headers("auditor_other_tenant")
    )

    tenant_a = role_client.get(
        "/api/v1/audit/events", headers=_headers("auditor")
    ).json()["events"]
    tenant_b = role_client.get(
        "/api/v1/audit/events", headers=_headers("auditor_other_tenant")
    ).json()["events"]
    all_tenants = role_client.get(
        "/api/v1/audit/events", headers=_headers("system_admin")
    ).json()["events"]

    assert tenant_a and {event["tenant_id"] for event in tenant_a} == {"tenant-a"}
    assert tenant_b and {event["tenant_id"] for event in tenant_b} == {"tenant-b"}
    assert {event["tenant_id"] for event in all_tenants} >= {
        "tenant-a",
        "tenant-b",
    }
