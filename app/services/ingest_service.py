from pathlib import Path

from app.config import settings
from app.rag.loader import load_documents
from app.rag.splitter import split_documents
from app.rag.vector_store import VectorStoreManager


def run_ingest(docs_dir: str = None) -> dict:
    docs_dir = docs_dir or "docs/source"
    full_path = str(Path(docs_dir).resolve())

    docs = load_documents(full_path)
    chunks = split_documents(docs, settings.chunk_size, settings.chunk_overlap)

    vsm = VectorStoreManager()
    result = vsm.add_chunks(chunks)

    stats = vsm.get_stats()
    return {
        "status": "ok",
        "chunks_added": result["added"],
        "chunks_skipped": result["skipped"],
        "total_chunks": stats["total_chunks"],
    }


def get_document_list() -> dict:
    from app.rag.loader import load_documents
    from app.rag.splitter import split_documents
    from collections import Counter

    docs = load_documents("docs/source")
    chunks = split_documents(docs, settings.chunk_size, settings.chunk_overlap)

    counters = Counter(c["doc_id"] for c in chunks)
    doc_list = [
        {
            "doc_id": d["doc_id"],
            "title": d["title"],
            "category": d["category"],
            "chunk_count": counters.get(d["doc_id"], 0),
        }
        for d in docs
    ]
    return {"documents": doc_list, "total": len(doc_list)}
