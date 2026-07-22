import json

from scripts.export_grounding_documents import export_documents, render_document


def test_render_document_preserves_provenance_and_answer():
    record = {
        "record_id": "abc123",
        "question": "办理业务需要什么材料？",
        "answer": "需要申请表和身份证明。",
        "source_file": "官方.csv",
        "dataset_id": "www12136/Government_Open_Data_Set",
        "trust_tier": "official_unverified",
        "manual_source_verification_required": True,
    }

    filename, content = render_document(record)

    assert filename == "modelscope-abc123.md"
    assert "category: modelscope_official_qa" in content
    assert "source_file: 官方.csv" in content
    assert "## 回答\n\n需要申请表和身份证明。" in content
    assert "manual_source_verification_required: true" in content


def test_export_removes_stale_generated_documents(tmp_path):
    input_path = tmp_path / "records.jsonl"
    output_dir = tmp_path / "docs"
    output_dir.mkdir()
    (output_dir / "modelscope-stale.md").write_text("stale", encoding="utf-8")
    record = {
        "record_id": "fresh",
        "question": "办理业务需要什么材料？",
        "answer": "需要申请表和身份证明。",
        "source_file": "官方.csv",
        "dataset_id": "dataset",
        "trust_tier": "official_unverified",
    }
    input_path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")

    export_documents(input_path, output_dir)

    assert not (output_dir / "modelscope-stale.md").exists()
    assert (output_dir / "modelscope-fresh.md").exists()
