"""Export audited QA candidates as Markdown documents for isolated RAG tests."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _single_line(value: object) -> str:
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def render_document(record: dict) -> tuple[str, str]:
    record_id = record["record_id"]
    question = _single_line(record["question"])
    answer = record["answer"].strip()
    source_file = _single_line(record.get("source_file", "unknown"))
    dataset_id = _single_line(record.get("dataset_id", "unknown"))
    trust_tier = _single_line(record.get("trust_tier", "unknown"))
    manual_required = str(
        bool(record.get("manual_source_verification_required", True))
    ).lower()

    content = f"""---
title: {question}
category: modelscope_official_qa
updated_at: unknown
dataset_id: {dataset_id}
source_file: {source_file}
trust_tier: {trust_tier}
manual_source_verification_required: {manual_required}
---

## 问题

{question}

## 回答

{answer}
"""
    return f"modelscope-{record_id}.md", content


def export_documents(input_path: Path, output_dir: Path) -> int:
    output_dir.mkdir(parents=True, exist_ok=True)
    for stale in output_dir.glob("modelscope-*.md"):
        stale.unlink()
    count = 0
    for line in input_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        filename, content = render_document(json.loads(line))
        (output_dir / filename).write_text(content, encoding="utf-8")
        count += 1
    return count


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("output_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps({"exported": export_documents(args.input, args.output_dir)}))


if __name__ == "__main__":
    main()
