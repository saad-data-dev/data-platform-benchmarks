import logging
import os
import random
import re
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import pandas as pd
import polars as pl

from data_platform_benchmarks.connectors.database import Database
from data_platform_benchmarks.core.environment import host, resources
from data_platform_benchmarks.core.model import (
    DATES,
    TABLES,
    TEXT,
    read_json,
    write_json,
)
from data_platform_benchmarks.runners.campaign import (
    dataset_manifest,
    digest,
    fingerprint,
    is_timeout,
    timestamp,
)
from data_platform_benchmarks.runners.pipeline_scenarios import (
    TRANSFORMATIONS,
    PandasTables,
    PolarsTables,
)

LOG = logging.getLogger(__name__)
APPROACHES = ("pandas", "polars", "postgres")


def pandas_inputs(directory: Path, manifest: dict) -> PandasTables:
    tables = {}
    for table, columns in TABLES.items():
        fields = [name for name in columns if name in DATES]
        frame = pd.read_csv(
            directory / f"{table}.csv",
            header=None,
            names=list(columns),
            dtype={
                name: "string" if name in TEXT else "int64"
                for name in columns
                if name not in DATES
            },
            parse_dates=fields,
            date_format="%Y-%m-%d",
            keep_default_na=False,
        )
        if len(frame) != manifest["tables"][table]["rows"] or any(
            frame[name].dtype.kind != "M" for name in fields
        ):
            raise ValueError(f"Pandas parsed unexpected rows or date types for {table}")
        tables[table] = frame
    return tables


def polars_inputs(directory: Path, manifest: dict) -> PolarsTables:
    tables = {}
    for table, columns in TABLES.items():
        frame = pl.read_csv(
            directory / f"{table}.csv",
            has_header=False,
            n_threads=1,
            schema={
                name: pl.String
                if name in TEXT
                else pl.Date
                if name in DATES
                else pl.Int64
                for name in columns
            },
        )
        if frame.height != manifest["tables"][table]["rows"]:
            raise ValueError(f"Polars parsed unexpected rows for {table}")
        tables[table] = frame
    return tables


def sample_transform(compute: Callable[[], list], expected: dict) -> dict:
    start = perf_counter()
    try:
        rows = compute()
        elapsed = 1000 * (perf_counter() - start)
        actual = {"rows": len(rows), "sha256": digest(rows)}
        return {
            "client_ms": elapsed,
            "status": "ok" if actual == expected else "mismatch",
            **actual,
        }
    except Exception as error:
        return {
            "status": "timeout" if is_timeout(error) else "error",
            "error_type": type(error).__name__,
            "client_ms": 1000 * (perf_counter() - start),
        }


def pipeline_campaign(
    directory: Path, settings: dict, resume: str | None = None
) -> str:
    os.environ.setdefault("POLARS_MAX_THREADS", "1")
    manifest = dataset_manifest(directory)
    hardware = host()
    polars_threads = pl.thread_pool_size()
    cid = resume or uuid4().hex
    root = Path("results/raw") / cid
    metadata_path = root / "campaign.json"
    source = fingerprint()
    if resume:
        state = read_json(metadata_path)
        if state.get("finished_at"):
            raise ValueError("This campaign has already finished")
        expected = (
            state["source"],
            state["settings"],
            state["manifest"],
            state["polars_threads"],
        )
        if expected != (source, settings, manifest, polars_threads):
            raise ValueError(
                "Cannot resume: source, settings, data or Polars thread pool changed"
            )
        for key in (
            "os",
            "python",
            "cpu_model",
            "logical_cpus_available",
            "MemTotal",
            "packages",
        ):
            if state["hardware"][key] != hardware[key]:
                raise ValueError(f"Cannot resume: host {key} changed")
        namespace = state["postgres_namespace"]
        if not re.fullmatch(r"dpb_[a-f0-9]{12}", namespace):
            raise ValueError("Invalid PostgreSQL namespace")
        state["resumed_at"].append(timestamp())
    else:
        namespace = "dpb_" + uuid4().hex[:12]
        state = {
            "id": cid,
            "started_at": timestamp(),
            "settings": settings,
            "hardware": hardware,
            "dataset": str(directory),
            "manifest": manifest,
            "source": source,
            "postgres_namespace": namespace,
            "polars_threads": polars_threads,
            "resumed_at": [],
            "preparation": [],
        }

    preparation = {"started_at": timestamp()}
    timer = perf_counter()
    pandas = pandas_inputs(directory, manifest)
    preparation["pandas_seconds"] = perf_counter() - timer
    timer = perf_counter()
    polars = polars_inputs(directory, manifest)
    preparation["polars_seconds"] = perf_counter() - timer
    db = Database("postgres", settings["timeout"], 1)
    if not resume:
        timer = perf_counter()
        preparation["postgres_table_copy_seconds"] = db.load(
            namespace, directory, manifest, "reference"
        )
        preparation["postgres_seconds"] = perf_counter() - timer
    pg = db.metadata(namespace)
    configuration = {
        "version": pg["version"],
        "allocation": resources("postgres"),
        "server_settings": pg["settings"],
        "session_max_parallel_workers_per_gather": 0,
    }
    if resume and state["postgres"] != configuration:
        raise ValueError("Cannot resume: PostgreSQL configuration changed")
    state["postgres"] = configuration
    state["preparation"].append(preparation)

    with db.session() as session:
        session.autocommit = True
        with session.cursor() as cursor:
            cursor.execute("SET max_parallel_workers_per_gather = 0")

        def compute(scenario: str, approach: str) -> list:
            task = TRANSFORMATIONS[scenario]
            if approach == "pandas":
                return list(task.pandas(pandas).itertuples(index=False, name=None))
            if approach == "polars":
                return task.polars(polars).collect().rows()
            return db.query(session, task.sql.format(db=namespace))[0]

        validation = {}
        for name in settings["scenarios"]:
            outcomes = {}
            for approach in APPROACHES:
                rows = compute(name, approach)
                outcomes[approach] = {"rows": len(rows), "sha256": digest(rows)}
            validation[name] = outcomes
        if resume and state["validation"] != validation:
            raise ValueError("Cannot resume: result validation changed")
        state["validation"] = validation
        write_json(metadata_path, state)
        for name, outcomes in validation.items():
            if len({outcome["sha256"] for outcome in outcomes.values()}) != 1:
                raise ValueError(
                    f"Transformation mismatch: {name}. Evidence: {metadata_path}"
                )
        jobs = list(
            enumerate(
                (name, approach, repetition)
                for repetition in range(settings["repetitions"])
                for name in settings["scenarios"]
                for approach in APPROACHES
            )
        )
        if settings["order"] == "random":
            random.Random(settings["order_seed"]).shuffle(jobs)
        warmed = set()
        for index, (name, approach, repeat) in jobs:
            checkpoint = root / "batches" / f"{index:06}.json"
            if checkpoint.exists():
                continue
            key = (name, approach)
            if key not in warmed:
                for _ in range(settings["warmups"]):
                    try:
                        compute(name, approach)
                    except Exception as error:
                        LOG.warning(
                            "pipeline_warmup_failed scenario=%s approach=%s type=%s",
                            name,
                            approach,
                            type(error).__name__,
                        )
                warmed.add(key)
            outcome = sample_transform(
                lambda name=name, approach=approach: compute(name, approach),
                validation[name][approach],
            )
            write_json(
                checkpoint,
                {
                    "campaign_id": cid,
                    "scenario": name,
                    "approach": approach,
                    "batch": index,
                    "repetition": repeat,
                    "recorded_at": timestamp(),
                    **outcome,
                },
            )
    samples = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    write_json(root / "samples.json", samples)
    pl.from_dicts(samples, infer_schema_length=None).write_csv(root / "samples.csv")
    state.update(
        finished_at=timestamp(),
        failed_samples=sum(row["status"] != "ok" for row in samples),
    )
    write_json(metadata_path, state)
    LOG.info("pipeline_campaign_complete campaign=%s samples=%s", cid, len(samples))
    return cid
