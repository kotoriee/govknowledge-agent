"""Normalize ModelScope government QA CSV files into auditable JSONL."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path


QUESTION_FIELDS = ("instruction", "问题", "问", "question")
ANSWER_FIELDS = ("output", "回答", "答", "answer")


def _first_value(row: dict[str, str], fields: tuple[str, ...]) -> str:
    for field in fields:
        value = (row.get(field) or "").strip()
        if value:
            return value
    return ""


def _source_metadata(path: Path) -> tuple[str, str | None]:
    if path.stem == "官方":
        return "official", None
    region = path.stem
    for suffix in ("市民问答", "问答"):
        region = region.removesuffix(suffix)
    return "oral", region or None


def convert_csv_files(
    paths: list[Path], limit: int | None = None
) -> tuple[list[dict], dict[str, int]]:
    records: list[dict] = []
    seen: set[str] = set()
    stats = {"read": 0, "accepted": 0, "duplicates": 0, "invalid": 0}

    for path in paths:
        source_type, region = _source_metadata(path)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                stats["read"] += 1
                question = _first_value(row, QUESTION_FIELDS)
                answer = _first_value(row, ANSWER_FIELDS)
                if not question or not answer:
                    stats["invalid"] += 1
                    continue

                digest = hashlib.sha256(
                    f"{question}\n{answer}".encode("utf-8")
                ).hexdigest()
                if digest in seen:
                    stats["duplicates"] += 1
                    continue
                seen.add(digest)

                records.append(
                    {
                        "record_id": digest[:16],
                        "question": question,
                        "answer": answer,
                        "source_type": source_type,
                        "region": region,
                        "source_file": path.name,
                        "license": "Apache-2.0",
                        "dataset_id": "www12136/Government_Open_Data_Set",
                    }
                )
                stats["accepted"] += 1

    if limit is not None:
        records = records[:limit]
        stats["accepted"] = len(records)
    return records, stats


def write_jsonl(records: list[dict], output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def stratified_sample(
    records: list[dict], official_limit: int, oral_limit: int
) -> list[dict]:
    ordered = sorted(records, key=lambda record: record["record_id"])
    official = [r for r in ordered if r["source_type"] == "official"]
    oral = [r for r in ordered if r["source_type"] == "oral"]
    return official[:official_limit] + oral[:oral_limit]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--sample-output", type=Path)
    parser.add_argument("--official-limit", type=int, default=150)
    parser.add_argument("--oral-limit", type=int, default=150)
    args = parser.parse_args()

    paths = sorted(args.input_dir.rglob("*.csv"))
    records, stats = convert_csv_files(paths, limit=args.limit)
    write_jsonl(records, args.output)
    if args.sample_output:
        sample = stratified_sample(
            records,
            official_limit=args.official_limit,
            oral_limit=args.oral_limit,
        )
        write_jsonl(sample, args.sample_output)
    print(json.dumps(stats, ensure_ascii=False))


if __name__ == "__main__":
    main()
