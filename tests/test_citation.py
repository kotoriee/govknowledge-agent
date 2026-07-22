import pytest

from app.graph.nodes import verify_citations


def test_verify_valid_citations():
    state = {
        "answer": "社保缴费比例为单位16% [来源：社保缴纳指南#社保缴纳指南-0000]",
        "retrieved_docs": [
            {"chunk_id": "社保缴纳指南-0000", "doc_id": "社保缴纳指南", "title": "社保缴纳指南", "score": 0.85}
        ],
    }
    result = verify_citations(state)
    assert result["status"] == "grounded"


def test_verify_invalid_citations():
    state = {
        "answer": "引用不存在的内容 [来源：伪造文档#fake-0000]",
        "retrieved_docs": [
            {"chunk_id": "真实文档-0000", "doc_id": "真实文档", "title": "真实文档", "score": 0.85}
        ],
    }
    result = verify_citations(state)
    assert result["status"] == "needs_retry"


def test_verify_no_citations_pass():
    state = {
        "answer": "知识库中没有相关信息",
        "retrieved_docs": [],
    }
    result = verify_citations(state)
    assert result["status"] == "grounded"


def test_verify_missing_citation_with_evidence_fails():
    state = {
        "answer": "这是一个没有标注来源的确定性回答。",
        "retrieved_docs": [
            {"chunk_id": "doc-0000", "doc_id": "doc", "title": "文档", "score": 0.85}
        ],
    }

    result = verify_citations(state)

    assert result["status"] == "needs_retry"


def test_verify_invalid_citation_refuses_after_one_retry():
    state = {
        "answer": "回答 [来源：伪造文档#fake-0000]",
        "retrieved_docs": [
            {"chunk_id": "doc-0000", "doc_id": "doc", "title": "文档", "score": 0.9}
        ],
        "attempt_count": 1,
    }

    result = verify_citations(state)

    assert result["status"] == "refused"
    assert result["attempt_count"] == 1
