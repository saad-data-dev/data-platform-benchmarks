import logging
import random
from pathlib import Path
from uuid import uuid4

import polars as pl

from data_platform_benchmarks.connectors.database import Database
from data_platform_benchmarks.core.environment import host, resources
from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.runners.campaign import (
    dataset_manifest,
    digest,
    fingerprint,
    timed,
    timestamp,
)

LOG = logging.getLogger(__name__)
TABLES = ("unpartitioned", "partitioned")
PREDICATES = {
    "one-day": "WHERE order_day >= DATE '2024-11-29' AND order_day < DATE '2024-11-30'",
    "one-month": "WHERE order_day >= DATE '2024-11-01' AND order_day < DATE '2024-12-01'",
    "one-year": "WHERE order_day >= DATE '2024-01-01' AND order_day < DATE '2025-01-01'",
    "all-dates": "",
}
DESCRIPTION = {
    "one-day": "Count items and sum revenue on a single day",
    "one-month": "Count items and sum revenue over one calendar month",
    "one-year": "Count items and sum revenue over twelve months",
    "all-dates": "Count items and sum revenue across the entire table",
}


def month_ranges() -> list[tuple[str, str, str]]:
    result = []
    for year in (2023, 2024):
        for month in range(1, 13):
            start = f"{year}-{month:02}-01"
            end = f"{year + 1}-01-01" if month == 12 else f"{year}-{month + 1:02}-01"
            result.append((f"p{year}_{month:02}", start, end))
    return result


def scanned_relations(node: dict) -> set[str]:
    relations = set()
    if node.get("Actual Loops", 0) > 0 and "Relation Name" in node:
        relations.add(node["Relation Name"])
    for child in node.get("Plans", []):
        relations.update(scanned_relations(child))
    return relations


def partition_campaign(directory: Path, settings: dict) -> str:
    manifest = dataset_manifest(directory)
    cid = uuid4().hex
    root = Path("results/raw") / cid
    namespace = f"dpb_{cid[:12]}"
    db = Database("postgres", settings["timeout"], 1)
    started_at = timestamp()
    db.load(namespace, directory, manifest, "reference")
    metadata = db.metadata(namespace)
    validation = {}
    queries = {}
    ranges = month_ranges()
    with db.session() as connection:
        session = connection.driver_connection
        session.autocommit = True
        with session.cursor() as cursor:
            cursor.execute("SET max_parallel_workers_per_gather = 0")
            cursor.execute("SET enable_partition_pruning = on")
            schema = """(order_day date NOT NULL, item_id bigint NOT NULL, order_id bigint NOT NULL,
                         product_id bigint NOT NULL, quantity bigint NOT NULL, revenue_cents bigint NOT NULL,
                         PRIMARY KEY (order_day, item_id))"""
            cursor.execute(f"CREATE TABLE {namespace}.unpartitioned {schema}")
            cursor.execute(
                f"CREATE TABLE {namespace}.partitioned {schema} PARTITION BY RANGE (order_day)"
            )
            for name, start, end in ranges:
                cursor.execute(f"""CREATE TABLE {namespace}.{name} PARTITION OF {namespace}.partitioned
                    FOR VALUES FROM ('{start}') TO ('{end}')""")
            source_sql = f"""SELECT o.order_day, i.item_id, i.order_id, i.product_id, i.quantity, i.revenue_cents
                FROM {namespace}.order_items i JOIN {namespace}.orders o USING (order_id)
                ORDER BY o.order_day, i.item_id"""
            storage = {}
            for layout in TABLES:
                cursor.execute(f"INSERT INTO {namespace}.{layout} {source_sql}")
                if cursor.rowcount != manifest["order_items"]:
                    raise ValueError(f"Unexpected row count in {layout}")
                cursor.execute(f"ANALYZE {namespace}.{layout}")
                if layout == "partitioned":
                    cursor.execute(
                        """SELECT sum(pg_total_relation_size(relid))::bigint
                           FROM pg_partition_tree(%s) WHERE isleaf""",
                        (f"{namespace}.{layout}",),
                    )
                else:
                    cursor.execute(
                        "SELECT pg_total_relation_size(%s)", (f"{namespace}.{layout}",)
                    )
                storage[layout] = cursor.fetchone()[0]
            left, right = (f"SELECT * FROM {namespace}.{layout}" for layout in TABLES)
            cursor.execute(
                f"SELECT NOT EXISTS (({left} EXCEPT ALL {right}) UNION ALL ({right} EXCEPT ALL {left}))"
            )
            if not cursor.fetchone()[0]:
                raise ValueError("The table layouts have different rows")
            for scenario in settings["scenarios"]:
                queries[scenario] = {
                    layout: f"SELECT count(*), coalesce(sum(revenue_cents), 0) FROM {namespace}.{layout} {PREDICATES[scenario]}"
                    for layout in TABLES
                }
                results = {
                    layout: db.query(session, sql)[0]
                    for layout, sql in queries[scenario].items()
                }
                hashes = {layout: digest(rows) for layout, rows in results.items()}
                if len(set(hashes.values())) != 1:
                    raise ValueError(f"Result mismatch: {scenario}")
                validation[scenario] = {
                    "digest": hashes[TABLES[0]],
                    "matched_items": results[TABLES[0]][0][0],
                }
            state = {
                "id": cid,
                "started_at": started_at,
                "manifest": manifest,
                "dataset": str(directory),
                "settings": settings,
                "source": fingerprint(),
                "hardware": host(),
                "postgres": {
                    "version": metadata["version"],
                    "settings": metadata["settings"],
                    "query_settings": {
                        "max_parallel_workers_per_gather": 0,
                        "enable_partition_pruning": True,
                    },
                    "allocation": resources("postgres"),
                    "namespace": namespace,
                },
                "storage_bytes": storage,
                "partition_count": len(ranges),
                "validation": validation,
            }
            write_json(root / "campaign.json", state)
            for layouts in queries.values():
                for sql in layouts.values():
                    for _ in range(settings["warmups"]):
                        db.query(session, sql)
            jobs = [
                (name, layout, rep)
                for rep in range(settings["repetitions"])
                for name in settings["scenarios"]
                for layout in TABLES
            ]
            if settings["order"] == "random":
                random.Random(settings["order_seed"]).shuffle(jobs)
            for index, (name, layout, rep) in enumerate(jobs):
                sample = timed(
                    db, session, queries[name][layout], validation[name]["digest"]
                )
                write_json(
                    root / "batches" / f"{index:06}.json",
                    {
                        "campaign_id": cid,
                        "scenario": name,
                        "layout": layout,
                        "repetition": rep,
                        "recorded_at": timestamp(),
                        **sample,
                    },
                )
            plans = {}
            for name, layouts in queries.items():
                plans[name] = {}
                for layout, sql in layouts.items():
                    cursor.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}")
                    plan = cursor.fetchone()[0][0]
                    root_plan = plan["Plan"]
                    plans[name][layout] = {
                        "relations": sorted(scanned_relations(root_plan)),
                        "shared_hit_blocks": root_plan.get("Shared Hit Blocks", 0),
                        "shared_read_blocks": root_plan.get("Shared Read Blocks", 0),
                        "plan": plan,
                    }
    samples = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    write_json(root / "samples.json", samples)
    pl.from_dicts(samples, infer_schema_length=None).write_csv(root / "samples.csv")
    write_json(root / "plans.json", plans)
    state.update(
        finished_at=timestamp(),
        failed_samples=sum(row["status"] != "ok" for row in samples),
    )
    write_json(root / "campaign.json", state)
    LOG.info("partition_campaign_complete campaign=%s samples=%s", cid, len(samples))
    return cid
