from unittest.mock import Mock

from app.rag.vector_store import VectorStoreManager


def test_search_exposes_relevance_not_chroma_distance():
    manager = object.__new__(VectorStoreManager)
    document = Mock()
    document.metadata = {
        "chunk_id": "doc-0000",
        "doc_id": "doc",
        "title": "文档",
        "category": "demo",
    }
    document.page_content = "内容"
    manager._vector_store = Mock()
    manager._vector_store.similarity_search_with_score.return_value = [(document, 0.2)]

    result = manager.search("问题", k=1)

    assert result[0]["distance"] == 0.2
    assert result[0]["score"] == 0.8


def test_search_preserves_full_chunk_for_answer_generation():
    manager = object.__new__(VectorStoreManager)
    document = Mock()
    document.metadata = {
        "chunk_id": "long-doc-0000",
        "doc_id": "long-doc",
        "title": "长文档",
        "category": "demo",
    }
    document.page_content = "完整正文" * 100
    manager._vector_store = Mock()
    manager._vector_store.similarity_search_with_score.return_value = [
        (document, 0.1)
    ]

    result = manager.search("长问题", k=1)

    assert result[0]["content"] == document.page_content
