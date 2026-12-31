import logging
import random
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import polars as pl

from data_platform_benchmarks.connectors.database import Database
from data_platform_benchmarks.core.environment import host, resources
from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.runners.campaign import (
    dataset_manifest,
    digest,
    fingerprint,
    is_timeout,
    timed,
    timestamp,
)

LOG = logging.getLogger(__name__)
INDEXES = {
    "pk_only": None,
    "btree_date": "USING btree (order_day)",
    "btree_customer_date": "USING btree (customer_id, order_day)",
    "brin_date": "USING brin (order_day) WITH (pages_per_range = 16)",
}
READS = {
    "date-range": "WHERE order_day >= DATE '2024-11-29' AND order_day < DATE '2024-12-02'",
    "customer-date": "WHERE customer_id = 100 AND order_day >= DATE '2024-01-01' AND order_day < DATE '2025-01-01'",
    "broad-range": "WHERE order_day >= DATE '2024-01-01' AND order_day < DATE '2025-01-01'",
}
WRITES = ("insert-batch", "update-date")
DESCRIPTION = {
    "date-range": "Aggregate a three-day date range",
    "customer-date": "Aggregate one customer's items within one year",
    "broad-range": "Aggregate one calendar year across customers",
    "insert-batch": "Insert a deterministic batch equal to 1% of the baseline",
    "update-date": "Shift the order date for 1% of existing rows",
}
FIELDS = (
    "item_id, order_id, product_id, customer_id, order_day, quantity, revenue_cents"
)


def plan_access(node: dict) -> list[str]:
    access = []
    if node.get("Actual Loops", 0) > 0 and (
        node.get("Index Name") or node.get("Relation Name")
    ):
        access.append(
            node["Node Type"] + ": " + (node.get("Index Name") or node["Relation Name"])
        )
    for child in node.get("Plans", []):
        access.extend(plan_access(child))
    return access


def exact_rows(cursor, first: str, second: str) -> bool:
    cursor.execute(f"""SELECT NOT EXISTS (
        (SELECT * FROM {first} EXCEPT ALL SELECT * FROM {second})
        UNION ALL (SELECT * FROM {second} EXCEPT ALL SELECT * FROM {first}))""")
    return cursor.fetchone()[0]


def prepare(cursor, namespace: str, rows: int) -> dict:
    cursor.execute(f"""CREATE TABLE {namespace}.base AS
        SELECT i.item_id, i.order_id, i.product_id, o.customer_id, o.order_day, i.quantity, i.revenue_cents
        FROM {namespace}.order_items i JOIN {namespace}.orders o USING (order_id)
        ORDER BY o.order_day, i.item_id""")
    if cursor.rowcount != rows:
        raise ValueError("Unexpected order-item count in indexing input")
    cursor.execute(f"ALTER TABLE {namespace}.base ADD PRIMARY KEY (item_id)")
    cursor.execute(f"""CREATE TABLE {namespace}.incoming AS
        SELECT item_id + {rows} AS item_id, order_id, product_id, customer_id,
               order_day, quantity, revenue_cents
        FROM {namespace}.base WHERE item_id % 100 = 0 ORDER BY order_day, item_id""")
    cursor.execute(f"""CREATE TABLE {namespace}.after_insert AS
        SELECT {FIELDS} FROM {namespace}.base UNION ALL SELECT {FIELDS} FROM {namespace}.incoming""")
    cursor.execute(f"""CREATE TABLE {namespace}.after_update AS
        SELECT item_id, order_id, product_id, customer_id,
               order_day + CASE WHEN item_id % 100 = 0 THEN 1 ELSE 0 END AS order_day,
               quantity, revenue_cents FROM {namespace}.base""")
    layouts = {}
    for layout, definition in INDEXES.items():
        cursor.execute(
            f"CREATE TABLE {namespace}.{layout} (LIKE {namespace}.base INCLUDING ALL)"
        )
        reset(cursor, namespace, layout)
        elapsed = 0.0
        secondary = 0
        if definition:
            start = perf_counter()
            cursor.execute(
                f"CREATE INDEX {layout}_secondary ON {namespace}.{layout} {definition}"
            )
            elapsed = (perf_counter() - start) * 1000
            cursor.execute(
                "SELECT pg_relation_size(%s)", (f"{namespace}.{layout}_secondary",)
            )
            secondary = cursor.fetchone()[0]
        cursor.execute(f"ANALYZE {namespace}.{layout}")
        cursor.execute("SELECT pg_total_relation_size(%s)", (f"{namespace}.{layout}",))
        layouts[layout] = {
            "definition": definition,
            "secondary_index_bytes": secondary,
            "build_ms": elapsed,
            "total_bytes": cursor.fetchone()[0],
        }
        if not exact_rows(cursor, f"{namespace}.{layout}", f"{namespace}.base"):
            raise ValueError(f"Input mismatch for {layout}")
    return layouts


def reset(cursor, namespace: str, layout: str) -> None:
    cursor.execute(f"TRUNCATE {namespace}.{layout}")
    cursor.execute(
        f"INSERT INTO {namespace}.{layout} SELECT {FIELDS} FROM {namespace}.base ORDER BY order_day, item_id"
    )


def write_sample(
    session, cursor, namespace: str, layout: str, scenario: str, changed: int
) -> dict:
    with session.transaction():
        reset(cursor, namespace, layout)
        cursor.execute(f"ANALYZE {namespace}.{layout}")
    target = f"{namespace}.{layout}"
    if scenario == "insert-batch":
        sql = f"INSERT INTO {target} SELECT {FIELDS} FROM {namespace}.incoming ORDER BY order_day, item_id"
        reference = f"{namespace}.after_insert"
    else:
        sql = f"UPDATE {target} SET order_day = order_day + 1 WHERE item_id % 100 = 0"
        reference = f"{namespace}.after_update"
    start = perf_counter()
    try:
        with session.transaction():
            cursor.execute(sql)
            affected = cursor.rowcount
        elapsed = (perf_counter() - start) * 1000
        valid = affected == changed and exact_rows(cursor, target, reference)
        return {
            "client_ms": elapsed,
            "affected_rows": affected,
            "status": "ok" if valid else "mismatch",
        }
    except Exception as error:
        return {
            "client_ms": (perf_counter() - start) * 1000,
            "status": "timeout" if is_timeout(error) else "error",
            "error_type": type(error).__name__,
        }


def indexing_campaign(directory: Path, settings: dict) -> str:
    manifest = dataset_manifest(directory)
    cid = uuid4().hex
    root = Path("results/raw") / cid
    namespace = f"dpb_{cid[:12]}"
    rows = manifest["order_items"]
    db = Database("postgres", settings["timeout"], 1)
    started_at = timestamp()
    db.load(namespace, directory, manifest, "reference")
    postgres = db.metadata(namespace)
    reads = [name for name in settings["scenarios"] if name in READS]
    writes = [name for name in settings["scenarios"] if name in WRITES]
    queries = {
        name: {
            layout: f"SELECT count(*), coalesce(sum(revenue_cents), 0) FROM {namespace}.{layout} {READS[name]}"
            for layout in INDEXES
        }
        for name in reads
    }
    preflight, plans = {}, {}
    with db.session() as connection:
        session = connection.driver_connection
        session.autocommit = True
        with session.cursor() as cursor:
            cursor.execute("SET max_parallel_workers_per_gather = 0")
            layouts = prepare(cursor, namespace, rows)
            for name, by_layout in queries.items():
                result = {
                    layout: db.query(session, sql)[0]
                    for layout, sql in by_layout.items()
                }
                hashes = {digest(values) for values in result.values()}
                if len(hashes) != 1:
                    raise ValueError(f"Read equivalence failed for {name}")
                preflight[name] = {
                    "digest": hashes.pop(),
                    "matched_items": result["pk_only"][0][0],
                }
            state = {
                "id": cid,
                "started_at": started_at,
                "manifest": manifest,
                "dataset": str(directory),
                "settings": settings,
                "source": fingerprint(),
                "hardware": host(),
                "layouts": layouts,
                "postgres": {
                    "version": postgres["version"],
                    "settings": postgres["settings"],
                    "session_max_parallel_workers_per_gather": 0,
                    "allocation": resources("postgres"),
                    "namespace": namespace,
                },
                "read_validation": preflight,
                "expected_write_rows": rows // 100,
            }
            write_json(root / "campaign.json", state)
            rng = random.Random(settings["order_seed"])
            index = 0
            for phase, scenarios in (("read", reads), ("write", writes)):
                for name in scenarios:
                    for layout in INDEXES:
                        for _ in range(settings["warmups"]):
                            if phase == "read":
                                db.query(session, queries[name][layout])
                            elif (
                                write_sample(
                                    session,
                                    cursor,
                                    namespace,
                                    layout,
                                    name,
                                    rows // 100,
                                )["status"]
                                != "ok"
                            ):
                                raise ValueError(
                                    f"Write preflight failed for {name}/{layout}"
                                )
                jobs = [
                    (name, layout, rep)
                    for rep in range(settings["repetitions"])
                    for name in scenarios
                    for layout in INDEXES
                ]
                if settings["order"] == "random":
                    rng.shuffle(jobs)
                for name, layout, rep in jobs:
                    result = (
                        timed(
                            db,
                            session,
                            queries[name][layout],
                            preflight[name]["digest"],
                        )
                        if phase == "read"
                        else write_sample(
                            session, cursor, namespace, layout, name, rows // 100
                        )
                    )
                    write_json(
                        root / "batches" / f"{index:06}.json",
                        {
                            "campaign_id": cid,
                            "scenario": name,
                            "phase": phase,
                            "layout": layout,
                            "repetition": rep,
                            "recorded_at": timestamp(),
                            **result,
                        },
                    )
                    index += 1
                if phase == "read":
                    for name, by_layout in queries.items():
                        plans[name] = {}
                        for layout, sql in by_layout.items():
                            cursor.execute(
                                f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"
                            )
                            plan = cursor.fetchone()[0][0]
                            plans[name][layout] = {
                                "access": plan_access(plan["Plan"]),
                                "plan": plan,
                            }
    records = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    write_json(root / "samples.json", records)
    pl.from_dicts(records, infer_schema_length=None).write_csv(root / "samples.csv")
    write_json(root / "plans.json", plans)
    state.update(
        finished_at=timestamp(),
        failed_samples=sum(item["status"] != "ok" for item in records),
    )
    write_json(root / "campaign.json", state)
    LOG.info("indexing_campaign_complete campaign=%s samples=%s", cid, len(records))
    return cid
