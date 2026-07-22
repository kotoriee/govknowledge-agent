from typing import Annotated

from fastapi import APIRouter, Depends

from app.schemas.models import IngestResponse
from app.security.access_store import AccessStore, get_access_store
from app.security.auth import (
    PERMISSION_KNOWLEDGE_INGEST,
    Principal,
    require_permission,
)
from app.services.ingest_service import run_ingest

router = APIRouter()


@router.post("/api/v1/ingest", response_model=IngestResponse)
async def ingest(
    principal: Annotated[
        Principal, Depends(require_permission(PERMISSION_KNOWLEDGE_INGEST))
    ],
    store: Annotated[AccessStore, Depends(get_access_store)],
):
    result = run_ingest()
    store.record_event(
        principal, "knowledge.ingest", "knowledge_base", "shared", "allowed"
    )
    return IngestResponse(
        status=result["status"],
        chunks_added=result["chunks_added"],
        chunks_skipped=result["chunks_skipped"],
        total_chunks=result["total_chunks"],
    )
