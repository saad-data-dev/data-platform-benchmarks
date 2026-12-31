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
    fingerprint,
    is_timeout,
    timestamp,
)

LOG = logging.getLogger(__name__)
RATES = {"light": 1, "medium": 5, "heavy": 10}
DESCRIPTION = {
    name: f"{rate}% each inserts, updates and deletes" for name, rate in RATES.items()
}
MODES = ("full", "incremental")
FIELDS = "item_id, order_id, product_id, quantity, revenue_cents"
DDL = "item_id bigint PRIMARY KEY, order_id bigint NOT NULL, product_id bigint NOT NULL, quantity bigint NOT NULL, revenue_cents bigint NOT NULL"


def stage(cursor, schema: str, name: str, rate: int, rows: int) -> dict:
    cursor.execute(f"""CREATE TABLE {schema}.{name}_updates AS
        SELECT item_id, revenue_cents + 100 AS revenue_cents
        FROM {schema}.base WHERE item_id % 100 < {rate}""")
    cursor.execute(f"""CREATE TABLE {schema}.{name}_deletes AS
        SELECT item_id FROM {schema}.base
        WHERE item_id % 100 >= {rate} AND item_id % 100 < {2 * rate}""")
    cursor.execute(f"""CREATE TABLE {schema}.{name}_inserts AS
        SELECT item_id + {rows} AS item_id, order_id, product_id, quantity, revenue_cents
        FROM {schema}.base WHERE item_id % 100 >= {rate} AND item_id % 100 < {2 * rate}""")
    cursor.execute(f"""CREATE TABLE {schema}.{name}_snapshot AS
        SELECT item_id, order_id, product_id, quantity,
               revenue_cents + CASE WHEN item_id % 100 < {rate} THEN 100 ELSE 0 END AS revenue_cents
        FROM {schema}.base
        WHERE item_id % 100 < {rate} OR item_id % 100 >= {2 * rate}
        UNION ALL SELECT {FIELDS} FROM {schema}.{name}_inserts""")
    counts = {}
    for kind in ("updates", "deletes", "inserts", "snapshot"):
        cursor.execute(f"ANALYZE {schema}.{name}_{kind}")
        cursor.execute(f"SELECT count(*) FROM {schema}.{name}_{kind}")
        counts[kind] = cursor.fetchone()[0]
    return counts


def apply_changes(cursor, schema: str, scenario: str, mode: str) -> dict:
    if mode == "full":
        cursor.execute(f"TRUNCATE {schema}.target")
        cursor.execute(
            f"INSERT INTO {schema}.target SELECT {FIELDS} FROM {schema}.{scenario}_snapshot"
        )
        return {"snapshot_rows": cursor.rowcount}
    cursor.execute(f"""DELETE FROM {schema}.target t USING {schema}.{scenario}_deletes d
        WHERE t.item_id = d.item_id""")
    deleted = cursor.rowcount
    cursor.execute(f"""UPDATE {schema}.target t SET revenue_cents = u.revenue_cents
        FROM {schema}.{scenario}_updates u WHERE t.item_id = u.item_id""")
    updated = cursor.rowcount
    cursor.execute(
        f"INSERT INTO {schema}.target SELECT {FIELDS} FROM {schema}.{scenario}_inserts"
    )
    return {"deletes": deleted, "updates": updated, "inserts": cursor.rowcount}


def equivalent(cursor, schema: str, scenario: str) -> bool:
    target = f"SELECT {FIELDS} FROM {schema}.target"
    snapshot = f"SELECT {FIELDS} FROM {schema}.{scenario}_snapshot"
    cursor.execute(
        f"SELECT NOT EXISTS (({target} EXCEPT ALL {snapshot}) UNION ALL ({snapshot} EXCEPT ALL {target}))"
    )
    return cursor.fetchone()[0]


def loading_campaign(directory: Path, settings: dict) -> str:
    manifest = dataset_manifest(directory)
    rows = manifest["order_items"]
    cid = uuid4().hex
    root = Path("results/raw") / cid
    schema = f"dpb_load_{cid[:12]}"
    db = Database("postgres", settings["timeout"], 1)
    state = {
        "id": cid,
        "started_at": timestamp(),
        "settings": settings,
        "dataset": str(directory),
        "manifest": manifest,
        "hardware": host(),
        "source": fingerprint(),
        "schema": schema,
        "postgres_allocation": resources("postgres"),
    }
    with db.session() as connection:
        session = connection.driver_connection
        session.autocommit = True
        with session.cursor() as cursor:
            cursor.execute("SELECT version(), current_setting('synchronous_commit')")
            state["postgres_version"], state["synchronous_commit"] = cursor.fetchone()
            cursor.execute("SET max_parallel_workers_per_gather=0")
            cursor.execute(f"CREATE SCHEMA {schema}")
            cursor.execute(f"CREATE TABLE {schema}.base ({DDL})")
            cursor.execute(f"CREATE TABLE {schema}.target ({DDL})")
            with (directory / "order_items.csv").open("rb") as file:
                with cursor.copy(
                    f"COPY {schema}.base FROM STDIN WITH (FORMAT csv)"
                ) as copy:
                    while chunk := file.read(1024 * 1024):
                        copy.write(chunk)
            cursor.execute(f"SELECT count(*) FROM {schema}.base")
            if cursor.fetchone()[0] != rows:
                raise ValueError("Loaded order_items count differs from the manifest")
            state["changes"] = {
                name: stage(cursor, schema, name, RATES[name], rows)
                for name in settings["scenarios"]
            }

            def measure(scenario: str, mode: str) -> dict:
                with session.transaction():
                    cursor.execute(f"TRUNCATE {schema}.target")
                    cursor.execute(
                        f"INSERT INTO {schema}.target SELECT {FIELDS} FROM {schema}.base"
                    )
                    cursor.execute(f"ANALYZE {schema}.target")
                start = perf_counter()
                try:
                    with session.transaction():
                        counts = apply_changes(cursor, schema, scenario, mode)
                    elapsed = 1000 * (perf_counter() - start)
                    expected = state["changes"][scenario]
                    target = (
                        {"snapshot_rows": expected["snapshot"]}
                        if mode == "full"
                        else {
                            key: expected[key]
                            for key in ("updates", "deletes", "inserts")
                        }
                    )
                    valid = counts == target and equivalent(cursor, schema, scenario)
                    return {
                        "client_ms": elapsed,
                        "status": "ok" if valid else "mismatch",
                        "applied": counts,
                    }
                except Exception as error:
                    return {
                        "client_ms": 1000 * (perf_counter() - start),
                        "status": "timeout" if is_timeout(error) else "error",
                        "error_type": type(error).__name__,
                    }

            write_json(root / "campaign.json", state)
            for name in settings["scenarios"]:
                for mode in MODES:
                    for _ in range(settings["warmups"]):
                        result = measure(name, mode)
                        if result["status"] != "ok":
                            raise ValueError(
                                f"Preflight failed for {name}/{mode}: {result['status']}"
                            )
            jobs = [
                (name, mode, rep)
                for rep in range(settings["repetitions"])
                for name in settings["scenarios"]
                for mode in MODES
            ]
            if settings["order"] == "random":
                random.Random(settings["order_seed"]).shuffle(jobs)
            for index, (name, mode, rep) in enumerate(jobs):
                result = measure(name, mode)
                write_json(
                    root / "batches" / f"{index:06}.json",
                    {
                        "campaign_id": cid,
                        "scenario": name,
                        "mode": mode,
                        "repetition": rep,
                        "recorded_at": timestamp(),
                        **result,
                    },
                )
    samples = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    write_json(root / "samples.json", samples)
    flat = [
        {key: value for key, value in row.items() if key != "applied"}
        | row.get("applied", {})
        for row in samples
    ]
    pl.from_dicts(flat, infer_schema_length=None).write_csv(root / "samples.csv")
    state.update(
        finished_at=timestamp(),
        failed_samples=sum(row["status"] != "ok" for row in samples),
    )
    write_json(root / "campaign.json", state)
    LOG.info("loading_campaign_complete campaign=%s samples=%s", cid, len(samples))
    return cid
