from pydantic import BaseModel, ConfigDict, Field
from typing import Optional


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: Optional[str] = Field(
        default=None, min_length=32, max_length=32, pattern=r"^[0-9a-f]{32}$"
    )
    question: str = Field(min_length=1, max_length=4000)
    category: Optional[str] = Field(default=None, min_length=1, max_length=100)


class Citation(BaseModel):
    doc_id: str
    chunk_id: str
    title: str


class Trace(BaseModel):
    retrieved_count: int = 0
    reranked_count: int = 0
    retrieved_doc_ids: list[str] = Field(default_factory=list)
    attempt_count: int = 0
    latency_ms: float = 0


class ChatResponse(BaseModel):
    thread_id: str
    answer: str
    status: str
    citations: list[Citation] = Field(default_factory=list)
    trace: Trace = Field(default_factory=Trace)


class IngestResponse(BaseModel):
    status: str
    chunks_added: int
    chunks_skipped: int
    total_chunks: int


class DocInfo(BaseModel):
    doc_id: str
    title: str
    category: str
    chunk_count: int


class DocumentsResponse(BaseModel):
    documents: list[DocInfo]
    total: int


class HealthResponse(BaseModel):
    status: str
    chunks_count: int
    rerank_enabled: bool


class SessionMessage(BaseModel):
    role: str
    content: str


class SessionResponse(BaseModel):
    thread_id: str
    messages: list[SessionMessage]


class AuditEvent(BaseModel):
    event_id: int
    actor_id: str
    tenant_id: str
    actor_role: str
    action: str
    resource_type: str
    resource_id: str
    outcome: str
    created_at: str


class AuditEventsResponse(BaseModel):
    events: list[AuditEvent]
