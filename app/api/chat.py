from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status

from app.schemas.models import (
    ChatRequest,
    ChatResponse,
    Citation,
    Trace,
    SessionResponse,
    SessionMessage,
)
from app.security.access_store import AccessStore, get_access_store
from app.security.auth import (
    PERMISSION_CHAT_USE,
    PERMISSION_EVALUATION_RUN,
    Principal,
    get_current_principal,
    require_permission,
)
from app.services.chat_service import process_chat, get_session_history

router = APIRouter()


@router.post("/api/v1/chat", response_model=ChatResponse)
async def chat(
    req: ChatRequest,
    principal: Annotated[
        Principal, Depends(require_permission(PERMISSION_CHAT_USE))
    ],
    store: Annotated[AccessStore, Depends(get_access_store)],
):
    if req.thread_id is None:
        thread_id = store.create_session(principal).thread_id
        store.record_event(
            principal, "session.create", "session", thread_id, "allowed"
        )
    else:
        thread_id = req.thread_id
        if not store.can_write_session(principal, thread_id):
            store.record_event(
                principal, "chat.write", "session", thread_id, "denied"
            )
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Session not found",
            )

    result = process_chat(thread_id, req.question, req.category)
    store.record_event(
        principal,
        "chat.write",
        "session",
        thread_id,
        "allowed" if result.get("status") != "error" else "error",
    )
    return ChatResponse(
        thread_id=thread_id,
        answer=result["answer"],
        status=result["status"],
        citations=[Citation(**c) for c in result["citations"]],
        trace=Trace(**result["trace"]),
    )


@router.post("/api/v1/evaluate")
async def evaluate(
    principal: Annotated[
        Principal, Depends(require_permission(PERMISSION_EVALUATION_RUN))
    ],
    store: Annotated[AccessStore, Depends(get_access_store)],
):
    from app.services.evaluation import run_evaluation

    report = run_evaluation()
    store.record_event(
        principal, "evaluation.run", "evaluation", "default", "allowed"
    )
    return report


@router.get("/api/v1/sessions/{thread_id}", response_model=SessionResponse)
async def get_session(
    thread_id: Annotated[
        str, Path(min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$")
    ],
    principal: Annotated[Principal, Depends(get_current_principal)],
    store: Annotated[AccessStore, Depends(get_access_store)],
):
    if not store.can_read_session(principal, thread_id):
        store.record_event(
            principal, "session.read", "session", thread_id, "denied"
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found",
        )
    messages = get_session_history(thread_id)
    store.record_event(
        principal, "session.read", "session", thread_id, "allowed"
    )
    return SessionResponse(
        thread_id=thread_id,
        messages=[SessionMessage(**m) for m in messages],
    )
