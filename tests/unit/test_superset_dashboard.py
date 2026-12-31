import pytest

from data_platform_benchmarks.reporting.superset_dashboard import paired
from data_platform_benchmarks.runners.campaign import digest
from data_platform_benchmarks.runners.superset_dashboard import (
    chart_digest,
    check_cache_keys,
)


def test_chart_data_is_normalized_and_compared_exactly():
    rows = [
        {"label": "web", "items": 2.0, "revenue_cents": 300},
        {"label": "app", "items": 1, "revenue_cents": 150.0},
    ]
    assert chart_digest(rows) == digest([("app", 1, 150), ("web", 2, 300)])
    rows[0]["revenue_cents"] = 300.5
    with pytest.raises(ValueError, match="integer"):
        chart_digest(rows)


@pytest.mark.parametrize("ttls,expected", [([-1, 300, 299], 3), ([300], 0), ([], 3)])
def test_unexpected_or_persistent_cache_keys_are_rejected(ttls, expected):
    with pytest.raises(ValueError, match="chart cache keys"):
        check_cache_keys(ttls, expected)


def test_expected_cache_keys_are_accepted():
    check_cache_keys([], 0)
    check_cache_keys([300, 299, 1], 3)


def test_paired_comparison_skips_trials_with_a_failed_visit():
    def sample(trial, mode, ms, status="ok"):
        return {"trial": trial, "mode": mode, "dashboard_ms": ms, "status": status}

    result = paired(
        [
            sample(0, "cache-disabled", 200.0),
            sample(0, "warm-cache", 100.0),
            sample(1, "warm-cache", 110.0),
            sample(1, "cache-disabled", 100.0),
            sample(2, "cache-disabled", 900.0),
            sample(2, "warm-cache", 1.0, "error"),
        ]
    )
    assert (result["pairs"], result["warm_faster"]) == (2, 1)
    assert result["median_saved_ms"] == 45
    assert result["median_saved_pct"] == 20
    assert paired([]) == {"pairs": 0}
