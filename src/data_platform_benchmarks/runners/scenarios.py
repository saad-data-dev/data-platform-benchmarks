from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    sql: str

    def query(self, engine: str, namespace: str) -> str:
        month = (
            "CAST(date_trunc('month', order_day) AS DATE)"
            if engine == "postgres"
            else "toStartOfMonth(order_day)"
        )
        return self.sql.format(db=namespace, month=month)


SCENARIOS = {
    item.name: item
    for item in (
        Scenario("count", "Count order items", "SELECT count(*) FROM {db}.order_items"),
        Scenario(
            "full-scan",
            "Read every item quantity and revenue without transferring every row",
            "SELECT sum(quantity + revenue_cents) FROM {db}.order_items",
        ),
        Scenario(
            "filtered-scan",
            "Summarize multi-unit items",
            "SELECT count(*), coalesce(sum(revenue_cents),0) FROM {db}.order_items WHERE quantity > 1",
        ),
        Scenario(
            "date-range",
            "Count orders in the 2024 holiday window",
            "SELECT count(*) FROM {db}.orders WHERE order_day >= DATE '2024-11-01' AND order_day < DATE '2025-01-01'",
        ),
        Scenario(
            "aggregation",
            "Sum and range of line revenues",
            "SELECT sum(revenue_cents), min(revenue_cents), max(revenue_cents) FROM {db}.order_items",
        ),
        Scenario(
            "group-by",
            "Count orders per channel",
            "SELECT channel, count(*) FROM {db}.orders GROUP BY channel ORDER BY channel",
        ),
        Scenario(
            "high-cardinality",
            "Summarize every order and consume all groups on the server",
            "SELECT count(*), sum(total), max(total) FROM (SELECT order_id, sum(revenue_cents) AS total FROM {db}.order_items GROUP BY order_id) AS per_order",
        ),
        Scenario(
            "order-by",
            "Sort a bounded cohort of orders with deterministic ties",
            "SELECT order_id, order_day FROM {db}.orders WHERE order_id <= 10000 ORDER BY order_day, order_id",
        ),
        Scenario(
            "top-n",
            "Find the best-selling products by revenue",
            "SELECT product_id, sum(revenue_cents) AS revenue FROM {db}.order_items GROUP BY product_id ORDER BY revenue DESC, product_id LIMIT 10",
        ),
        Scenario(
            "distinct",
            "Count exact distinct customers",
            "SELECT count(*) FROM (SELECT DISTINCT customer_id FROM {db}.orders) AS customers_seen",
        ),
        Scenario(
            "single-join",
            "Group line revenue by product category",
            "SELECT p.category, sum(i.revenue_cents) FROM {db}.order_items i JOIN {db}.products p ON i.product_id = p.product_id GROUP BY p.category ORDER BY p.category",
        ),
        Scenario(
            "multiple-joins",
            "Group line revenue by customer region and category",
            "SELECT c.region, p.category, sum(i.revenue_cents) FROM {db}.order_items i JOIN {db}.orders o ON i.order_id = o.order_id JOIN {db}.customers c ON o.customer_id = c.customer_id JOIN {db}.products p ON i.product_id = p.product_id GROUP BY c.region, p.category ORDER BY c.region, p.category",
        ),
        Scenario(
            "window",
            "Rank all orders per channel and retain the first ten",
            "SELECT channel, order_id, position FROM (SELECT channel, order_id, row_number() OVER (PARTITION BY channel ORDER BY order_day, order_id) AS position FROM {db}.orders) AS ranked WHERE position <= 10 ORDER BY channel, position",
        ),
        Scenario(
            "time-series",
            "Count orders by calendar month",
            "SELECT {month} AS month_start, count(*) FROM {db}.orders GROUP BY month_start ORDER BY month_start",
        ),
        Scenario(
            "complex",
            "Rank categories by 2024 paid-order revenue in each region",
            """WITH totals AS (
                   SELECT c.region AS region, p.category AS category, sum(i.revenue_cents) AS revenue
                   FROM {db}.order_items i JOIN {db}.orders o ON i.order_id = o.order_id
                   JOIN {db}.customers c ON o.customer_id = c.customer_id
                   JOIN {db}.products p ON i.product_id = p.product_id
                   JOIN {db}.payments pay ON pay.order_id = o.order_id
                   WHERE o.order_day >= DATE '2024-01-01' AND pay.amount_cents >= 2500
                   GROUP BY c.region, p.category
                 )
                 SELECT region, category, revenue, position FROM (
                   SELECT region, category, revenue,
                          row_number() OVER (PARTITION BY region ORDER BY revenue DESC, category) AS position
                   FROM totals
                 ) AS ranked WHERE position <= 3 ORDER BY region, position""",
        ),
    )
}
