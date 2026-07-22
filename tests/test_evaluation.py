import json

from app.services import evaluation


def _chat_response(*_args, **_kwargs):
    return {
        "status": "grounded",
        "answer": "命中答案",
        "citations": [],
        "trace": {"retrieved_doc_ids": ["expected-doc"]},
    }


def test_hit_at_5_uses_retrieval_results_not_final_citations(tmp_path, monkeypatch):
    eval_file = tmp_path / "qa.jsonl"
    eval_file.write_text(
        json.dumps(
            {
                "question": "怎么办理？",
                "expected_doc_ids": ["expected-doc"],
                "expected_answer_keywords": ["答案"],
                "type": "single_doc",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(evaluation, "process_chat", _chat_response)
    monkeypatch.setattr(
        evaluation,
        "search_knowledge_base",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("evaluation must use the graph's actual retrieval trace")
        ),
    )
    monkeypatch.setattr(evaluation, "_save_report", lambda _report: None)

    report = evaluation.run_evaluation(str(eval_file))

    assert report["retrieval_hit_at_5"] == "1/1 (100.0%)"
    assert report["details"][0]["hit"] is True


def test_ungrouped_multi_turn_question_is_not_claimed_as_context_success(
    tmp_path, monkeypatch
):
    eval_file = tmp_path / "qa.jsonl"
    eval_file.write_text(
        json.dumps(
            {
                "question": "它怎么办？",
                "expected_doc_ids": ["doc"],
                "expected_answer_keywords": ["答案"],
                "type": "multi_turn",
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        evaluation,
        "process_chat",
        lambda *_args, **_kwargs: {
            **_chat_response(),
            "trace": {"retrieved_doc_ids": ["doc"]},
        },
    )
    monkeypatch.setattr(
        evaluation,
        "search_knowledge_base",
        lambda *_args, **_kwargs: {"results": [{"doc_id": "doc"}]},
    )
    monkeypatch.setattr(evaluation, "_save_report", lambda _report: None)

    report = evaluation.run_evaluation(str(eval_file))

    assert report["multi_turn_context_rate"] == "N/A"
    assert report["details"][0]["context_ok"] is None


def test_custom_report_path_is_forwarded(tmp_path, monkeypatch):
    eval_file = tmp_path / "empty.jsonl"
    eval_file.write_text("", encoding="utf-8")
    captured = {}
    monkeypatch.setattr(
        evaluation,
        "_save_report",
        lambda report, path: captured.update(report=report, path=path),
    )

    evaluation.run_evaluation(str(eval_file), report_path="reports/custom.md")

    assert captured["path"] == "reports/custom.md"
