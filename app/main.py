from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from app.api.health import router as health_router
from app.api.ingest import router as ingest_router
from app.api.chat import router as chat_router
from app.api.audit import router as audit_router

app = FastAPI(
    title="GovKnowledge Agent",
    description="政务服务知识库问答与工单辅助原型",
    version="0.1.0",
)

app.include_router(health_router)
app.include_router(ingest_router)
app.include_router(chat_router)
app.include_router(audit_router)

web_dir = Path(__file__).parent.parent / "web"
web_index = web_dir / "index.html"
if web_index.exists():
    _index_html = web_index.read_text(encoding="utf-8")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def serve_ui():
        return _index_html
