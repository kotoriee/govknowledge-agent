from typing import Annotated

from fastapi import APIRouter, Depends

from app.schemas.models import HealthResponse, DocumentsResponse
from app.rag.vector_store import VectorStoreManager
from app.rag.reranker import rerank_enabled
from app.services.ingest_service import get_document_list
from app.security.access_store import AccessStore, get_access_store
from app.security.auth import (
    PERMISSION_DOCUMENTS_READ,
    Principal,
    require_permission,
)

router = APIRouter()


@router.get("/healthz", response_model=HealthResponse)
async def healthz():
    vsm = VectorStoreManager()
    stats = vsm.get_stats()
    return HealthResponse(
        status="ok",
        chunks_count=stats["total_chunks"],
        rerank_enabled=rerank_enabled(),
    )


@router.get("/api/v1/documents", response_model=DocumentsResponse)
async def list_documents(
    principal: Annotated[
        Principal, Depends(require_permission(PERMISSION_DOCUMENTS_READ))
    ],
    store: Annotated[AccessStore, Depends(get_access_store)],
):
    result = get_document_list()
    store.record_event(
        principal, "documents.list", "knowledge_base", "shared", "allowed"
    )
    return result
