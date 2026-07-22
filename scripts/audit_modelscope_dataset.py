"""Audit normalized ModelScope QA records before RAG ingestion."""

from __future__ import annotations

import argparse
import collections
import json
import re
from pathlib import Path


URL_RE = re.compile(r"https?://|www\.", re.IGNORECASE)
PHONE_RE = re.compile(r"(?<!\d)(?:\d[\s-]?){5,12}(?!\d)")
YEAR_RE = re.compile(r"(?:19|20)\d{2}年")
TIME_WORDS = ("截至", "目前", "现行", "最新", "今年", "本年度")
GROUNDING_EXCLUSIONS = {
    "091a1dfdde520450": "question_answer_mismatch",
}
VERIFIED_CORRECTIONS = {
    "09a8c3aa59dd8edb": {
        "old": "850％",
        "new": "85％",
        "tag": "verified_numeric_typo_850_to_85",
        "source": "https://www.hukou.gov.cn/ztzl/nzt/zcwtjjdwdk/xybj/202308/t20230826_6193552.html",
    }
}


def apply_quality_overrides(record: dict) -> dict:
    """Apply narrowly scoped, source-backed corrections without mutating input."""
    result = dict(record)
    correction = VERIFIED_CORRECTIONS.get(str(result.get("record_id", "")))
    if correction and correction["old"] in str(result.get("answer", "")):
        result["answer"] = result["answer"].replace(
            correction["old"], correction["new"]
        )
        result["quality_overrides"] = [correction["tag"]]
        result["verification_source"] = correction["source"]
    return result


def audit_record(record: dict) -> dict:
    record = apply_quality_overrides(record)
    question = record.get("question", "").strip()
    answer = record.get("answer", "").strip()
    combined = f"{question}\n{answer}"
    flags: list[str] = []

    if len(question) < 6:
        flags.append("short_question")
    if len(answer) < 20:
        flags.append("short_answer")
    if YEAR_RE.search(combined) or any(word in combined for word in TIME_WORDS):
        flags.append("time_sensitive")
    if URL_RE.search(combined):
        flags.append("contains_url")
    if PHONE_RE.search(combined):
        flags.append("contains_phone")
    exclusion = GROUNDING_EXCLUSIONS.get(str(record.get("record_id", "")))
    if exclusion:
        flags.append(exclusion)

    official = record.get("source_type") == "official"
    eligible = official and not flags
    return {
        **record,
        "flags": flags,
        "trust_tier": "official_unverified" if official else "reference_only",
        "eligible_for_grounding": eligible,
        "manual_source_verification_required": True,
    }


def select_candidates(records: list[dict], limit: int = 200) -> list[dict]:
    audited = [audit_record(record) for record in records]
    eligible = [record for record in audited if record["eligible_for_grounding"]]
    return sorted(eligible, key=lambda record: record["record_id"])[:limit]


def build_eval_set(records: list[dict], limit: int = 30) -> list[dict]:
    return [
        {
            "question": record["question"],
            "expected_doc_ids": [f"modelscope-{record['record_id']}"],
            "expected_answer_keywords": [],
            "type": "single_doc",
            "evaluation_scope": "pipeline_smoke_only",
        }
        for record in sorted(records, key=lambda item: item["record_id"])[:limit]
    ]


def read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def write_jsonl(records: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
        encoding="utf-8",
    )


def build_report(audited: list[dict], selected: list[dict]) -> dict:
    flag_counts = collections.Counter(
        flag for record in audited for flag in record["flags"]
    )
    tier_counts = collections.Counter(record["trust_tier"] for record in audited)
    return {
        "total": len(audited),
        "selected": len(selected),
        "trust_tiers": dict(tier_counts),
        "flags": dict(flag_counts),
        "manual_source_verification_required": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("audited_output", type=Path)
    parser.add_argument("candidate_output", type=Path)
    parser.add_argument("report_output", type=Path)
    parser.add_argument("--eval-output", type=Path)
    parser.add_argument("--limit", type=int, default=150)
    args = parser.parse_args()

    records = read_jsonl(args.input)
    audited = [audit_record(record) for record in records]
    selected = select_candidates(records, limit=args.limit)
    report = build_report(audited, selected)
    write_jsonl(audited, args.audited_output)
    write_jsonl(selected, args.candidate_output)
    if args.eval_output:
        write_jsonl(build_eval_set(selected), args.eval_output)
    args.report_output.parent.mkdir(parents=True, exist_ok=True)
    args.report_output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
