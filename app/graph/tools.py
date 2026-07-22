from app.rag.vector_store import VectorStoreManager
from app.rag.reranker import rerank

_vsm = None


def _get_vsm():
    global _vsm
    if _vsm is None:
        _vsm = VectorStoreManager()
    return _vsm


def search_knowledge_base(
    query: str, category: str = None, top_n: int = None
) -> dict:
    vsm = _get_vsm()
    results = vsm.search(query, category=category)
    reranked = rerank(query, results, top_n=top_n)
    return {"results": reranked, "raw_count": len(results), "reranked_count": len(reranked)}


def get_source_chunk(chunk_id: str) -> dict | None:
    vsm = _get_vsm()
    return vsm.get_chunk(chunk_id)
