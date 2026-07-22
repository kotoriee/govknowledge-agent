import csv

from scripts.prepare_modelscope_dataset import convert_csv_files, stratified_sample


def _write_csv(path, fieldnames, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def test_converts_official_and_oral_schemas(tmp_path):
    official = tmp_path / "官方.csv"
    oral = tmp_path / "湖北市民问答.csv"
    _write_csv(
        official,
        ["output", "instruction", "input"],
        [{"output": "办理材料", "instruction": "需要什么材料？", "input": ""}],
    )
    _write_csv(
        oral,
        ["问题", "回答"],
        [{"问题": "如何查询？", "回答": "可以在线查询。"}],
    )

    records, stats = convert_csv_files([official, oral])

    assert [record["source_type"] for record in records] == ["official", "oral"]
    assert records[0]["question"] == "需要什么材料？"
    assert records[0]["answer"] == "办理材料"
    assert records[1]["region"] == "湖北"
    assert stats["accepted"] == 2


def test_deduplicates_and_skips_empty_rows(tmp_path):
    source = tmp_path / "山东市民问答.csv"
    _write_csv(
        source,
        ["问题", "回答"],
        [
            {"问题": "重复问题", "回答": "相同回答"},
            {"问题": "重复问题", "回答": "相同回答"},
            {"问题": "", "回答": "没有问题"},
        ],
    )

    records, stats = convert_csv_files([source])

    assert len(records) == 1
    assert stats == {"read": 3, "accepted": 1, "duplicates": 1, "invalid": 1}
    assert len(records[0]["record_id"]) == 16


def test_limit_is_deterministic(tmp_path):
    source = tmp_path / "官方.csv"
    _write_csv(
        source,
        ["instruction", "output"],
        [
            {"instruction": "问题一", "output": "回答一"},
            {"instruction": "问题二", "output": "回答二"},
        ],
    )

    first, _ = convert_csv_files([source], limit=1)
    second, _ = convert_csv_files([source], limit=1)

    assert first == second
    assert len(first) == 1


def test_stratified_sample_balances_source_types():
    records = [
        {"record_id": f"o{i}", "source_type": "official"} for i in range(3)
    ] + [{"record_id": f"r{i}", "source_type": "oral"} for i in range(4)]

    sample = stratified_sample(records, official_limit=2, oral_limit=2)

    assert len(sample) == 4
    assert sum(r["source_type"] == "official" for r in sample) == 2
    assert sum(r["source_type"] == "oral" for r in sample) == 2
    assert sample == stratified_sample(records, official_limit=2, oral_limit=2)
