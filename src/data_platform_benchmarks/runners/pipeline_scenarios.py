from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd
import polars as pl

PandasTables = dict[str, pd.DataFrame]
PolarsTables = dict[str, pl.DataFrame]


@dataclass(frozen=True)
class Transformation:
    description: str
    sql: str
    pandas: Callable[[PandasTables], pd.DataFrame]
    polars: Callable[[PolarsTables], pl.LazyFrame]


def pandas_filter(tables: PandasTables) -> pd.DataFrame:
    items = tables["order_items"]
    return items.loc[items.quantity > 1, ["item_id", "revenue_cents"]].sort_values(
        "item_id"
    )


def polars_filter(tables: PolarsTables) -> pl.LazyFrame:
    return (
        tables["order_items"]
        .lazy()
        .filter(pl.col("quantity") > 1)
        .select("item_id", "revenue_cents")
        .sort("item_id")
    )


def pandas_group(tables: PandasTables) -> pd.DataFrame:
    return (
        tables["order_items"]
        .groupby("product_id", sort=False, as_index=False)
        .agg(item_count=("item_id", "size"), revenue_cents=("revenue_cents", "sum"))
        .sort_values("product_id")
    )


def polars_group(tables: PolarsTables) -> pl.LazyFrame:
    return (
        tables["order_items"]
        .lazy()
        .group_by("product_id")
        .agg(pl.len().cast(pl.Int64).alias("item_count"), pl.col("revenue_cents").sum())
        .sort("product_id")
    )


def pandas_join(tables: PandasTables) -> pd.DataFrame:
    return (
        tables["order_items"][["order_id", "product_id", "revenue_cents"]]
        .merge(tables["orders"][["order_id", "channel"]], on="order_id", sort=False)
        .merge(
            tables["products"][["product_id", "category"]], on="product_id", sort=False
        )
        .groupby(["channel", "category"], sort=False, as_index=False)
        .agg(item_count=("order_id", "size"), revenue_cents=("revenue_cents", "sum"))
        .sort_values(["channel", "category"])
    )


def polars_join(tables: PolarsTables) -> pl.LazyFrame:
    return (
        tables["order_items"]
        .lazy()
        .select("order_id", "product_id", "revenue_cents")
        .join(tables["orders"].lazy().select("order_id", "channel"), on="order_id")
        .join(
            tables["products"].lazy().select("product_id", "category"), on="product_id"
        )
        .group_by("channel", "category")
        .agg(pl.len().cast(pl.Int64).alias("item_count"), pl.col("revenue_cents").sum())
        .sort("channel", "category")
    )


def pandas_window(tables: PandasTables) -> pd.DataFrame:
    ranked = tables["orders"][["channel", "order_day", "order_id"]].sort_values(
        ["channel", "order_day", "order_id"]
    )
    ranked["position"] = ranked.groupby("channel", sort=False).cumcount() + 1
    return ranked.loc[ranked.position <= 10, ["channel", "order_id", "position"]]


def polars_window(tables: PolarsTables) -> pl.LazyFrame:
    return (
        tables["orders"]
        .lazy()
        .sort("channel", "order_day", "order_id")
        .with_columns(
            pl.col("order_id")
            .cum_count()
            .over("channel")
            .cast(pl.Int64)
            .alias("position")
        )
        .filter(pl.col("position") <= 10)
        .select("channel", "order_id", "position")
        .sort("channel", "position")
    )


TRANSFORMATIONS = {
    "filter-project": Transformation(
        "Return item IDs and revenue for quantities greater than one",
        "SELECT item_id, revenue_cents FROM {db}.order_items WHERE quantity > 1 ORDER BY item_id",
        pandas_filter,
        polars_filter,
    ),
    "group-products": Transformation(
        "Count items and sum integer revenue per product",
        """SELECT product_id, count(*) AS item_count, sum(revenue_cents) AS revenue_cents
           FROM {db}.order_items GROUP BY product_id ORDER BY product_id""",
        pandas_group,
        polars_group,
    ),
    "join-rollup": Transformation(
        "Join order items to orders and products, then roll up by channel and category",
        """SELECT o.channel, p.category, count(*) AS item_count, sum(i.revenue_cents) AS revenue_cents
           FROM {db}.order_items i JOIN {db}.orders o ON i.order_id = o.order_id
           JOIN {db}.products p ON i.product_id = p.product_id
           GROUP BY o.channel, p.category ORDER BY o.channel COLLATE "C", p.category COLLATE "C"
        """,
        pandas_join,
        polars_join,
    ),
    "window-top-orders": Transformation(
        "Rank all orders per channel by day and order ID, then keep the first ten",
        """SELECT channel, order_id, position FROM (
              SELECT channel, order_id, row_number() OVER (
                  PARTITION BY channel ORDER BY order_day, order_id
              ) AS position FROM {db}.orders
           ) AS ranked WHERE position <= 10 ORDER BY channel COLLATE "C", position""",
        pandas_window,
        polars_window,
    ),
}
