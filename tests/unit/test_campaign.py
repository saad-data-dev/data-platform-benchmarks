from datetime import date
from decimal import Decimal

import pytest

from data_platform_benchmarks.cli import identifier, parser, selection
from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.metrics.statistics import summarize
from data_platform_benchmarks.runners.campaign import digest, timed
from data_platform_benchmarks.runners.scenarios import SCENARIOS


def test_exact_digest_and_scenarios():
    assert len(SCENARIOS) == 15
    for scenario in SCENARIOS.values():
        for engine in ("postgres", "clickhouse"):
            sql = scenario.query(engine, "dpb_benchmark")
            assert "dpb_benchmark." in sql and "{" not in sql
    assert digest([[Decimal("1"), date(2024, 1, 1)]]) == digest([(1, "2024-01-01")])
    assert digest([[1], [2]]) != digest([[2], [1]])


def test_distribution_and_empty_case():
    assert summarize([])["median"] is None
    assert summarize([1])["stdev"] is None
    result = summarize([1, 2, 3, 4, 5])
    assert result["median"] == 3
    assert result["p95"] == pytest.approx(4.8)
    assert result["p99_flag"] == "sparse tail"


def test_invalid_selection_and_checkpoint(tmp_path):
    with pytest.raises(ValueError):
        selection("postgres,postgres", ["postgres"])
    with pytest.raises(ValueError):
        identifier("../..")
    assert not parser().parse_args(["benchmark", "--data", "."]).allow_stress
    path = tmp_path / "checkpoints" / "status.json"
    write_json(path, {"before": 1})
    with pytest.raises(ValueError):
        write_json(path, {"bad": float("nan")})
    assert read_json(path) == {"before": 1}
    assert list(path.parent.iterdir()) == [path]


def test_timeout_and_mismatch():
    class Timeout:
        def query(self, session, sql):
            raise TimeoutError

    class Different:
        def query(self, session, sql):
            return [(2,)], None

    assert timed(Timeout(), None, "SELECT 1", digest([(1,)]))["status"] == "timeout"
    assert timed(Different(), None, "SELECT 1", digest([(1,)]))["status"] == "mismatch"
