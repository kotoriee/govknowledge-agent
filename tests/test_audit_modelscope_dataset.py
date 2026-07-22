from scripts.audit_modelscope_dataset import (
    audit_record,
    build_eval_set,
    select_candidates,
)


def _record(**overrides):
    base = {
        "record_id": "abc",
        "question": "办理业务需要什么材料？",
        "answer": "申请人需要提交申请表、身份证明和相关业务材料。",
        "source_type": "official",
        "region": None,
    }
    base.update(overrides)
    return base


def test_audit_flags_quality_and_freshness_risks():
    result = audit_record(
        _record(
            question="材料？",
            answer="截至2023年，请拨打12345或访问https://example.gov.cn。",
        )
    )

    assert "short_question" in result["flags"]
    assert "time_sensitive" in result["flags"]
    assert "contains_url" in result["flags"]
    assert "contains_phone" in result["flags"]


def test_oral_records_are_reference_only():
    result = audit_record(_record(source_type="oral", region="湖北"))

    assert result["trust_tier"] == "reference_only"
    assert result["eligible_for_grounding"] is False


def test_select_candidates_keeps_only_clean_official_records():
    records = [
        _record(record_id="clean-b"),
        _record(record_id="clean-a"),
        _record(record_id="oral", source_type="oral"),
        _record(record_id="short", answer="太短"),
        _record(record_id="dated", answer="截至2023年，办理流程以当年通知为准。"),
    ]

    selected = select_candidates(records, limit=10)

    assert [record["record_id"] for record in selected] == ["clean-a", "clean-b"]
    assert selected[0]["trust_tier"] == "official_unverified"


def test_build_eval_set_uses_exported_document_ids():
    items = build_eval_set([_record(record_id="abc")], limit=1)

    assert items == [
        {
            "question": "办理业务需要什么材料？",
            "expected_doc_ids": ["modelscope-abc"],
            "expected_answer_keywords": [],
            "type": "single_doc",
            "evaluation_scope": "pipeline_smoke_only",
        }
    ]


def test_audit_excludes_known_question_answer_mismatch():
    result = audit_record(
        _record(
            record_id="091a1dfdde520450",
            question="上海市政府如何推动上海国际经济中心建设？",
            answer="持续完善疫情诊断、检测和救治措施。",
        )
    )

    assert "question_answer_mismatch" in result["flags"]
    assert result["eligible_for_grounding"] is False


def test_audit_applies_verified_medical_rate_correction():
    result = audit_record(
        _record(
            record_id="09a8c3aa59dd8edb",
            answer="三级医院住院可报销政策范围内费用的850％。",
        )
    )

    assert "850％" not in result["answer"]
    assert "85％" in result["answer"]
    assert result["quality_overrides"] == ["verified_numeric_typo_850_to_85"]
    assert result["verification_source"].startswith("https://www.hukou.gov.cn/")
