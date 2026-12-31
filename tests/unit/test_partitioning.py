from data_platform_benchmarks.runners.partitioning import (
    month_ranges,
    scanned_relations,
)


def test_month_ranges_cover_both_dataset_years():
    ranges = month_ranges()
    assert len(ranges) == 24
    assert ranges[0] == ("p2023_01", "2023-01-01", "2023-02-01")
    assert ranges[-1] == ("p2024_12", "2024-12-01", "2025-01-01")
    assert all(
        left[2] == right[1] for left, right in zip(ranges[:-1], ranges[1:], strict=True)
    )


def test_scan_summary_excludes_unexecuted_partitions():
    plan = {
        "Actual Loops": 1,
        "Plans": [
            {"Actual Loops": 1, "Relation Name": "p2024_11"},
            {"Actual Loops": 0, "Relation Name": "p2024_12"},
        ],
    }
    assert scanned_relations(plan) == {"p2024_11"}
