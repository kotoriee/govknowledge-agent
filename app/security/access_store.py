"""Persistent session ownership and metadata-only audit storage."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
import sqlite3
from typing import Iterator
import uuid

from app.config import settings
from app.security.auth import (
    PERMISSION_AUDIT_READ_ALL,
    PERMISSION_AUDIT_READ_TENANT,
    PERMISSION_CHAT_USE,
    PERMISSION_SESSION_READ_ALL,
    PERMISSION_SESSION_READ_OWN,
    PERMISSION_SESSION_READ_TENANT,
    Principal,
)


@dataclass(frozen=True, slots=True)
class SessionRecord:
    thread_id: str
    owner_id: str
    tenant_id: str
    created_at: str


@dataclass(frozen=True, slots=True)
class AuditRecord:
    event_id: int
    actor_id: str
    tenant_id: str
    actor_role: str
    action: str
    resource_type: str
    resource_id: str
    outcome: str
    created_at: str


class AccessStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    thread_id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_events (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    actor_role TEXT NOT NULL,
                    action TEXT NOT NULL,
                    resource_type TEXT NOT NULL,
                    resource_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS ix_audit_tenant_event "
                "ON audit_events (tenant_id, event_id DESC)"
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS audit_events_no_update
                BEFORE UPDATE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END
                """
            )
            connection.execute(
                """
                CREATE TRIGGER IF NOT EXISTS audit_events_no_delete
                BEFORE DELETE ON audit_events
                BEGIN
                    SELECT RAISE(ABORT, 'audit events are append-only');
                END
                """
            )

    def create_session(self, principal: Principal) -> SessionRecord:
        thread_id = uuid.uuid4().hex
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO sessions (thread_id, owner_id, tenant_id, created_at) "
                "VALUES (?, ?, ?, ?)",
                (thread_id, principal.user_id, principal.tenant_id, created_at),
            )
        return SessionRecord(
            thread_id=thread_id,
            owner_id=principal.user_id,
            tenant_id=principal.tenant_id,
            created_at=created_at,
        )

    def get_session(self, thread_id: str) -> SessionRecord | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT thread_id, owner_id, tenant_id, created_at "
                "FROM sessions WHERE thread_id = ?",
                (thread_id,),
            ).fetchone()
        return SessionRecord(**dict(row)) if row else None

    def can_read_session(self, principal: Principal, thread_id: str) -> bool:
        session = self.get_session(thread_id)
        if session is None:
            return False
        if principal.has_permission(PERMISSION_SESSION_READ_ALL):
            return True
        if (
            principal.has_permission(PERMISSION_SESSION_READ_TENANT)
            and session.tenant_id == principal.tenant_id
        ):
            return True
        return (
            principal.has_permission(PERMISSION_SESSION_READ_OWN)
            and session.tenant_id == principal.tenant_id
            and session.owner_id == principal.user_id
        )

    def can_write_session(self, principal: Principal, thread_id: str) -> bool:
        session = self.get_session(thread_id)
        return bool(
            session
            and session.tenant_id == principal.tenant_id
            and session.owner_id == principal.user_id
            and principal.has_permission(PERMISSION_CHAT_USE)
        )

    def record_event(
        self,
        principal: Principal,
        action: str,
        resource_type: str,
        resource_id: str,
        outcome: str,
    ) -> None:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO audit_events (
                    actor_id, tenant_id, actor_role, action, resource_type,
                    resource_id, outcome, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    principal.user_id,
                    principal.tenant_id,
                    principal.role,
                    action,
                    resource_type,
                    resource_id,
                    outcome,
                    created_at,
                ),
            )

    def list_events(self, principal: Principal, limit: int = 50) -> list[AuditRecord]:
        if principal.has_permission(PERMISSION_AUDIT_READ_ALL):
            query = (
                "SELECT event_id, actor_id, tenant_id, actor_role, action, "
                "resource_type, resource_id, outcome, created_at "
                "FROM audit_events ORDER BY event_id DESC LIMIT ?"
            )
            params: tuple[object, ...] = (limit,)
        elif principal.has_permission(PERMISSION_AUDIT_READ_TENANT):
            query = (
                "SELECT event_id, actor_id, tenant_id, actor_role, action, "
                "resource_type, resource_id, outcome, created_at "
                "FROM audit_events WHERE tenant_id = ? "
                "ORDER BY event_id DESC LIMIT ?"
            )
            params = (principal.tenant_id, limit)
        else:
            return []
        with self._connection() as connection:
            rows = connection.execute(query, params).fetchall()
        return [AuditRecord(**dict(row)) for row in rows]


@lru_cache(maxsize=16)
def _store_for_path(path: str) -> AccessStore:
    return AccessStore(path)


def get_access_store() -> AccessStore:
    return _store_for_path(settings.auth_db_path)
