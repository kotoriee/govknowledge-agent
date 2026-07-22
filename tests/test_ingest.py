from app.rag.loader import load_documents
from app.rag.splitter import split_documents
from app.rag.vector_store import VectorStoreManager


def test_load_12_documents():
    docs = load_documents("docs/source")
    assert len(docs) >= 12


def test_split_produces_chunks():
    docs = load_documents("docs/source")
    chunks = split_documents(docs, 800, 120)
    assert len(chunks) >= 12
    for c in chunks:
        assert "chunk_id" in c
        assert "content_hash" in c
        assert "doc_id" in c
        assert "category" in c


def test_dedup_does_not_grow():
    vsm = VectorStoreManager()
    vsm.clear()
    docs = load_documents("docs/source")
    chunks = split_documents(docs, 800, 120)
    r1 = vsm.add_chunks(chunks)
    r2 = vsm.add_chunks(chunks)
    stats = vsm.get_stats()
    assert r1["added"] == stats["total_chunks"]
    assert r2["added"] == 0


def test_search_returns_results():
    vsm = VectorStoreManager()
    results = vsm.search("社保缴纳比例", k=5)
    assert len(results) > 0
    assert "chunk_id" in results[0]
    assert "score" in results[0]


def test_filter_by_category():
    vsm = VectorStoreManager()
    results = vsm.search("办理", category="market_supervision")
    for r in results:
        assert r["category"] == "market_supervision"


def test_get_chunk_by_id():
    vsm = VectorStoreManager()
    results = vsm.search("社保卡", k=1)
    if results:
        chunk = vsm.get_chunk(results[0]["chunk_id"])
        assert chunk is not None
        assert "content" in chunk
