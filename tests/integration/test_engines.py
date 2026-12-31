import os

import pytest
from dotenv import load_dotenv

from data_platform_benchmarks.core.model import ENGINES
from data_platform_benchmarks.generators.ecommerce import generate
from data_platform_benchmarks.runners.campaign import load_dataset, precheck
from data_platform_benchmarks.runners.scenarios import SCENARIOS

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("DPB_INTEGRATION") != "1",
        reason="Set DPB_INTEGRATION=1 with both engines running",
    ),
]


@pytest.mark.parametrize("layout", ["reference", "tuned"])
def test_load_and_all_scenarios(tmp_path, layout):
    load_dotenv()
    dataset = generate(tmp_path, 10001, 314)
    loaded = load_dataset(dataset, list(ENGINES), layout, 60, 2)
    results = precheck(
        loaded, {"engines": ENGINES, "timeout": 30, "threads": 2}, list(SCENARIOS)
    )
    assert len(results) == 15
    for result in results.values():
        assert result["postgres"] == result["clickhouse"]
    for engine in ENGINES:
        assert loaded["engines"][engine]["storage_bytes"] > 0
        assert loaded["engines"][engine]["client_ingestion_rows_per_second"] > 0
