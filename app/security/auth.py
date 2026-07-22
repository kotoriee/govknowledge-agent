"""Authentication and explicit role-to-permission mapping for the pilot API."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import re
from typing import Annotated, Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings


PERMISSION_CHAT_USE = "chat:use"
PERMISSION_SESSION_READ_OWN = "session:read_own"
PERMISSION_SESSION_READ_TENANT = "session:read_tenant"
PERMISSION_SESSION_READ_ALL = "session:read_all"
PERMISSION_DOCUMENTS_READ = "documents:read"
PERMISSION_KNOWLEDGE_INGEST = "knowledge:ingest"
PERMISSION_EVALUATION_RUN = "evaluation:run"
PERMISSION_AUDIT_READ_TENANT = "audit:read_tenant"
PERMISSION_AUDIT_READ_ALL = "audit:read_all"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "citizen": frozenset(
        {PERMISSION_CHAT_USE, PERMISSION_SESSION_READ_OWN}
    ),
    "staff": frozenset(
        {
            PERMISSION_CHAT_USE,
            PERMISSION_SESSION_READ_OWN,
            PERMISSION_DOCUMENTS_READ,
        }
    ),
    "knowledge_admin": frozenset(
        {
            PERMISSION_CHAT_USE,
            PERMISSION_SESSION_READ_OWN,
            PERMISSION_DOCUMENTS_READ,
            PERMISSION_KNOWLEDGE_INGEST,
        }
    ),
    "auditor": frozenset(
        {
            PERMISSION_DOCUMENTS_READ,
            PERMISSION_SESSION_READ_TENANT,
            PERMISSION_AUDIT_READ_TENANT,
        }
    ),
    # Platform administration is deliberately not allowed to write chat sessions.
    "system_admin": frozenset(
        {
            PERMISSION_DOCUMENTS_READ,
            PERMISSION_EVALUATION_RUN,
            PERMISSION_SESSION_READ_ALL,
            PERMISSION_AUDIT_READ_ALL,
        }
    ),
}

_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_bearer = HTTPBearer(auto_error=False)


class AuthenticationConfigError(ValueError):
    """Raised when the server-side principal registry is invalid."""


class InvalidCredentialsError(ValueError):
    """Raised when a presented token is not known."""


@dataclass(frozen=True, slots=True)
class Principal:
    user_id: str
    tenant_id: str
    role: str
    permissions: frozenset[str]

    @classmethod
    def create(cls, user_id: str, tenant_id: str, role: str) -> "Principal":
        if not _IDENTIFIER_RE.fullmatch(user_id):
            raise ValueError("Invalid user identifier")
        if not _IDENTIFIER_RE.fullmatch(tenant_id):
            raise ValueError("Invalid tenant identifier")
        try:
            permissions = ROLE_PERMISSIONS[role]
        except KeyError as exc:
            raise ValueError("Unknown role") from exc
        return cls(user_id, tenant_id, role, permissions)

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions


def _load_registry(raw_json: str) -> list[tuple[Principal, str]]:
    try:
        rows = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise AuthenticationConfigError("Invalid authentication configuration") from exc
    if not isinstance(rows, list) or not rows:
        raise AuthenticationConfigError("Authentication is not configured")

    registry: list[tuple[Principal, str]] = []
    seen_digests: set[str] = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "user_id",
            "tenant_id",
            "role",
            "token_sha256",
        }:
            raise AuthenticationConfigError("Invalid authentication configuration")
        digest = row["token_sha256"]
        if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
            raise AuthenticationConfigError("Invalid authentication configuration")
        if digest in seen_digests:
            raise AuthenticationConfigError("Duplicate token digest")
        try:
            principal = Principal.create(
                row["user_id"], row["tenant_id"], row["role"]
            )
        except (TypeError, ValueError) as exc:
            raise AuthenticationConfigError(
                "Invalid authentication configuration"
            ) from exc
        seen_digests.add(digest)
        registry.append((principal, digest))
    return registry


def get_principal_for_token(token: str, raw_json: str) -> Principal:
    """Resolve a high-entropy bearer token without retaining its plaintext."""
    if not isinstance(token, str) or not 20 <= len(token) <= 512:
        raise InvalidCredentialsError("Invalid credentials")
    presented_digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    matched: Principal | None = None
    for principal, expected_digest in _load_registry(raw_json):
        if hmac.compare_digest(presented_digest, expected_digest):
            matched = principal
    if matched is None:
        raise InvalidCredentialsError("Invalid credentials")
    return matched


def get_current_principal(
    credentials: Annotated[
        HTTPAuthorizationCredentials | None, Depends(_bearer)
    ],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return get_principal_for_token(
            credentials.credentials, settings.auth_principals_json
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except AuthenticationConfigError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication unavailable",
        ) from exc


def require_permission(permission: str) -> Callable[..., Principal]:
    def dependency(
        principal: Annotated[Principal, Depends(get_current_principal)],
    ) -> Principal:
        if not principal.has_permission(permission):
            # Import lazily to avoid an auth/access-store import cycle.
            from app.security.access_store import get_access_store

            get_access_store().record_event(
                principal,
                "permission.check",
                "permission",
                permission,
                "denied",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Permission denied",
            )
        return principal

    return dependency
