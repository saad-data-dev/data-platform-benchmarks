import pandas as pd
import polars as pl
import pytest

from data_platform_benchmarks.runners.campaign import digest
from data_platform_benchmarks.runners.pipeline_scenarios import TRANSFORMATIONS

DATA = {
    "order_items": {
        "item_id": [3, 1, 2],
        "order_id": [20, 10, 10],
        "product_id": [100, 100, 101],
        "quantity": [2, 1, 3],
        "revenue_cents": [800, 400, 1500],
    },
    "orders": {
        "order_id": [20, 10],
        "channel": ["web", "web"],
        "order_day": ["2024-01-01", "2024-01-01"],
    },
    "products": {"product_id": [101, 100], "category": ["food", "books"]},
}


@pytest.mark.parametrize(
    ("scenario", "expected"),
    [
        ("filter-project", [(2, 1500), (3, 800)]),
        ("group-products", [(100, 2, 1200), (101, 1, 1500)]),
        ("join-rollup", [("web", "books", 2, 1200), ("web", "food", 1, 1500)]),
        ("window-top-orders", [("web", 10, 1), ("web", 20, 2)]),
    ],
)
def test_transformations_return_known_exact_results(scenario, expected):
    task = TRANSFORMATIONS[scenario]
    pandas = {name: pd.DataFrame(values) for name, values in DATA.items()}
    polars = {name: pl.DataFrame(values) for name, values in DATA.items()}
    assert digest(
        list(task.pandas(pandas).itertuples(index=False, name=None))
    ) == digest(expected)
    assert digest(task.polars(polars).collect().rows()) == digest(expected)
