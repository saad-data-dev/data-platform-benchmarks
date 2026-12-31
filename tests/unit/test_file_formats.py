import pyarrow.parquet as pq
import pytest

from data_platform_benchmarks.generators.ecommerce import generate
from data_platform_benchmarks.runners.file_formats import (
    FORMATS,
    scan,
    workloads,
    write_parquet,
)


@pytest.mark.parametrize("codec", ["parquet-none", "parquet-snappy", "parquet-zstd"])
def test_scan_matches_csv_across_row_group_boundaries(tmp_path, codec):
    generated = generate(tmp_path, 1001, 21)
    original = generated / "order_items.csv"
    converted = tmp_path / f"{codec}.parquet"
    write_parquet(original, converted, FORMATS[codec], row_group_size=121)
    metadata = pq.read_metadata(converted)
    assert metadata.num_rows == 1001
    assert metadata.num_row_groups == 9
    assert metadata.row_group(0).num_rows == 121
    assert metadata.row_group(8).num_rows == 33
    for name, workload in workloads(1001).items():
        csv = scan(original, "csv", workload)
        parquet = scan(converted, codec, workload)
        assert parquet["sha256"] == csv["sha256"]
        assert parquet["rows"] == csv["rows"] == (50 if name == "order-range" else 1001)
        assert parquet["read_ms"] > 0
