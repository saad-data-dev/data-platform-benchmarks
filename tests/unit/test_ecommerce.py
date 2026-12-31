import csv

import pyarrow.csv as arrow_csv
import pytest

from data_platform_benchmarks.core.model import PARENT_KEYS, TABLES, read_json
from data_platform_benchmarks.generators.ecommerce import generate
from data_platform_benchmarks.runners.campaign import dataset_manifest


def test_reproducibility_and_integrity(tmp_path):
    left = generate(tmp_path / "one", 10001, 42)
    right = generate(tmp_path / "two", 10001, 42)
    changed = generate(tmp_path / "three", 10001, 43)
    manifest = dataset_manifest(left)
    assert manifest == dataset_manifest(right)
    assert manifest != dataset_manifest(changed)
    with pytest.raises(ValueError, match="already exists"):
        generate(tmp_path / "one", 10001, 42)
    tables = {}
    for table, columns in TABLES.items():
        path = left / f"{table}.csv"
        tables[table] = arrow_csv.read_csv(
            path, read_options=arrow_csv.ReadOptions(column_names=list(columns))
        )
        assert tables[table].num_rows == manifest["tables"][table]["rows"]
        keys = tables[table][columns[0]].to_pylist()
        assert keys == list(range(1, len(keys) + 1))
    for table, links in PARENT_KEYS.items():
        for column, parent in links.items():
            assert set(tables[table][column].to_pylist()) <= set(
                tables[parent][column].to_pylist()
            )
    totals = (
        tables["order_items"].group_by("order_id").aggregate([("revenue_cents", "sum")])
    )
    expected = dict(
        zip(
            totals["order_id"].to_pylist(),
            totals["revenue_cents_sum"].to_pylist(),
            strict=True,
        )
    )
    records = tables["payments"].to_pylist()
    assert {row["order_id"]: row["amount_cents"] for row in records} == expected
    with (left / "orders.csv").open("a") as handle:
        handle.write("0,0,2024-01-01,web\n")
    with pytest.raises(ValueError, match="checksum or size"):
        dataset_manifest(left)


def test_tiny_and_invalid_inputs(tmp_path):
    directory = generate(tmp_path, 1, 0)
    manifest = read_json(directory / "manifest.json")
    for table in TABLES:
        with (directory / f"{table}.csv").open() as handle:
            assert list(csv.reader(handle))[0][0] == "1"
        assert manifest["tables"][table]["rows"] == 1
    for rows, seed in [(0, 0), (1, -1), (100_000_001, 0)]:
        with pytest.raises(ValueError):
            generate(tmp_path, rows, seed)
