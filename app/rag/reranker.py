from sentence_transformers import CrossEncoder

from app.config import settings


_reranker = None


def _get_reranker():
    global _reranker
    if _reranker is None:
        _reranker = CrossEncoder(settings.reranker_model)
    return _reranker


def rerank(query: str, candidates: list[dict], top_n: int = None) -> list[dict]:
    if not candidates:
        return []
    if not settings.rerank_enabled:
        return candidates[:top_n]
    top_n = top_n or settings.rerank_top_n
    model = _get_reranker()
    pairs = [(query, c["content"]) for c in candidates]
    scores = model.predict(pairs)
    for c, s in zip(candidates, scores):
        c["rerank_score"] = float(s)
    candidates.sort(key=lambda x: x["rerank_score"], reverse=True)
    return candidates[:top_n]


def rerank_enabled() -> bool:
    return settings.rerank_enabled
