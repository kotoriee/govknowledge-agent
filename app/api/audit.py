from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.schemas.models import AuditEvent, AuditEventsResponse
from app.security.access_store import AccessStore, get_access_store
from app.security.auth import (
    PERMISSION_AUDIT_READ_ALL,
    PERMISSION_AUDIT_READ_TENANT,
    Principal,
    get_current_principal,
)

router = APIRouter()


@router.get("/api/v1/audit/events", response_model=AuditEventsResponse)
async def list_audit_events(
    principal: Annotated[Principal, Depends(get_current_principal)],
    store: Annotated[AccessStore, Depends(get_access_store)],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    if not (
        principal.has_permission(PERMISSION_AUDIT_READ_TENANT)
        or principal.has_permission(PERMISSION_AUDIT_READ_ALL)
    ):
        store.record_event(
            principal, "audit.list", "audit", principal.tenant_id, "denied"
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied",
        )
    records = store.list_events(principal, limit)
    store.record_event(
        principal, "audit.list", "audit", principal.tenant_id, "allowed"
    )
    return AuditEventsResponse(
        events=[AuditEvent(**asdict(record)) for record in records]
    )
