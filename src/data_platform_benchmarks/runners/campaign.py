import hashlib
import json
import logging
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from time import perf_counter, sleep
from uuid import uuid4

import polars as pl
from clickhouse_connect.driver.exceptions import ClickHouseError

from data_platform_benchmarks.connectors.database import Database
from data_platform_benchmarks.core.environment import docker, host, resources
from data_platform_benchmarks.core.model import TABLES, read_json, sha256, write_json
from data_platform_benchmarks.metrics.container import container_samples
from data_platform_benchmarks.runners.scenarios import SCENARIOS

LOG = logging.getLogger(__name__)


def timestamp() -> str:
    return datetime.now(UTC).isoformat()


def fingerprint() -> dict:
    files = (
        sorted(Path("src").rglob("*.py"))
        + sorted(Path("infrastructure").glob("*.xml"))
        + [
            Path(name)
            for name in (
                "docker-compose.yml",
                "configs/profiles.toml",
                "pyproject.toml",
                "uv.lock",
            )
        ]
    )
    return {str(path): sha256(path) for path in files}


def dataset_manifest(directory: Path) -> dict:
    manifest = read_json(directory / "manifest.json")
    if manifest["dataset"] != "ecommerce" or set(manifest["tables"]) != set(TABLES):
        raise ValueError("Invalid ecommerce dataset manifest")
    for table, expected in manifest["tables"].items():
        file = directory / f"{table}.csv"
        if (
            file.stat().st_size != expected["bytes"]
            or sha256(file) != expected["sha256"]
        ):
            raise ValueError(f"Dataset checksum or size mismatch: {file}")
    return manifest


def load_dataset(
    directory: Path, engines: list[str], layout: str, timeout: int, threads: int
) -> dict:
    manifest = dataset_manifest(directory)
    namespace = "dpb_" + uuid4().hex[:12]
    loads = {}
    for engine in engines:
        db = Database(engine, timeout, threads)
        start = perf_counter()
        tables = db.load(namespace, directory, manifest, layout)
        total = perf_counter() - start
        rows = sum(info["rows"] for info in manifest["tables"].values())
        loads[engine] = {
            "namespace": namespace,
            "table_client_ingestion_seconds": tables,
            "client_load_validate_seconds": total,
            "client_ingestion_rows_per_second": rows / sum(tables.values()),
            "allocation": resources(engine),
            **db.metadata(namespace),
        }
        LOG.info(
            "load_complete engine=%s rows=%s namespace=%s", engine, rows, namespace
        )
    record = {
        "dataset": str(directory),
        "manifest": manifest,
        "layout": layout,
        "loaded_at": timestamp(),
        "engines": loads,
    }
    write_json(directory / f"load-{layout}.json", record)
    return record


def canonical(value):
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        if value != value.to_integral_value():
            raise ValueError("Expected integer-exact SQL outputs")
        return int(value)
    return value


def digest(rows: list) -> str:
    data = [[canonical(value) for value in row] for row in rows]
    encoded = json.dumps(
        data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def timed(db, session, sql: str, expected: str) -> dict:
    start = perf_counter()
    try:
        rows, query_id = db.query(session, sql)
        elapsed = (perf_counter() - start) * 1000
        actual = digest(rows)
        return {
            "status": "ok" if actual == expected else "mismatch",
            "client_ms": elapsed,
            "query_id": query_id,
            "result_rows": len(rows),
            "result_sha256": actual,
        }
    except Exception as error:
        return {
            "status": "timeout" if is_timeout(error) else "error",
            "client_ms": (perf_counter() - start) * 1000,
            "error_type": type(error).__name__,
        }


def is_timeout(error: Exception) -> bool:
    return (
        isinstance(error, TimeoutError)
        or getattr(error, "sqlstate", None) == "57014"
        or "timeout" in str(error).lower()
        or "time limit" in str(error).lower()
    )


def restart(engine: str) -> None:
    docker("compose", "restart", engine)
    for _ in range(60):
        item = resources(engine)
        if (
            item
            and docker(
                "inspect",
                "-f",
                "{{.State.Health.Status}}",
                item["container"],
                capture=True,
            ).strip()
            == "healthy"
        ):
            return
        sleep(1)
    raise RuntimeError(f"{engine} failed its health check after restart")


def precheck(load: dict, settings: dict, names: list) -> dict:
    results = {}
    for name in names:
        hashes = {}
        for engine in settings["engines"]:
            db = Database(engine, settings["timeout"], settings["threads"])
            target = load["engines"][engine]["namespace"]
            with db.session() as session:
                rows, _ = db.query(session, SCENARIOS[name].query(engine, target))
            hashes[engine] = {"sha256": digest(rows), "rows": len(rows)}
        results[name] = hashes
    return results


def run(load: dict, settings: dict, resume: str | None = None) -> str:
    campaign_id = resume or uuid4().hex
    root = Path("results/raw") / campaign_id
    metadata_path = root / "campaign.json"
    engine_state = {}
    for engine in settings["engines"]:
        db = Database(engine, settings["timeout"], settings["threads"])
        engine_state[engine] = {
            **db.metadata(load["engines"][engine]["namespace"]),
            "allocation": resources(engine),
        }
    csv_bytes = sum(item["bytes"] for item in load["manifest"]["tables"].values())
    for item in engine_state.values():
        size = item["storage_bytes"]
        item["csv_to_table_storage_ratio"] = csv_bytes / size if size else None
    allocations = [item["allocation"] for item in engine_state.values()]
    controlled = (
        len(allocations) == 2
        and all(
            item and item["cpus"] > 0 and item["memory_bytes"] > 0
            for item in allocations
        )
        and all(
            allocations[0][key] == allocations[1][key]
            for key in ("cpus", "memory_bytes", "cpuset", "memory_swap_bytes")
        )
    )
    if settings["cache"] == "restart" and not all(allocations):
        raise ValueError(
            "Engine restart measurements require managed Compose containers"
        )
    if settings["profile"] == "stress" and not controlled:
        raise ValueError(
            "Stress requires both engines with matching explicit Compose resource limits"
        )
    state = {
        "id": campaign_id,
        "started_at": timestamp(),
        "hardware": host(),
        "settings": settings,
        "load": load,
        "engine_state": engine_state,
        "source": fingerprint(),
        "matched_container_limits": controlled,
        "resumed_at": [],
        "validation": precheck(load, settings, settings["scenarios"]),
    }
    if resume:
        previous = read_json(metadata_path)
        for key in ("source", "settings", "load", "validation"):
            if state[key] != previous[key]:
                raise ValueError(f"Cannot resume: changed {key}")
        for engine, item in state["engine_state"].items():
            for key in ("version", "settings", "allocation"):
                if item[key] != previous["engine_state"][engine][key]:
                    raise ValueError(f"Cannot resume: changed {engine} {key}")
        for key in (
            "os",
            "python",
            "cpu_model",
            "logical_cpus_available",
            "MemTotal",
            "packages",
        ):
            if state["hardware"][key] != previous["hardware"][key]:
                raise ValueError(f"Cannot resume: changed host {key}")
        state = previous
        if state.get("finished_at"):
            raise ValueError("This campaign has already finished")
        state["resumed_at"].append(timestamp())
    write_json(metadata_path, state)
    for name, hashes in state["validation"].items():
        if len({item["sha256"] for item in hashes.values()}) != 1:
            raise ValueError(
                f"Result mismatch in {name}. Validation evidence: {metadata_path}"
            )
    batches = list(
        enumerate(
            (name, engine, repetition)
            for repetition in range(settings["repetitions"])
            for name in settings["scenarios"]
            for engine in settings["engines"]
        )
    )
    if settings["order"] == "random":
        random.Random(settings["order_seed"]).shuffle(batches)
    warmed: set[tuple[str, str]] = set()
    with container_samples(
        root, engine_state, settings.get("container_sample_seconds")
    ):
        for index, (name, engine, repetition) in batches:
            checkpoint = root / "batches" / f"{index:06}.json"
            if checkpoint.exists():
                continue
            db = Database(engine, settings["timeout"], settings["threads"])
            sql = SCENARIOS[name].query(engine, load["engines"][engine]["namespace"])
            expected = state["validation"][name][engine]["sha256"]
            if settings["cache"] == "restart":
                restart(engine)
            with ExitStack() as stack:
                sessions = [
                    stack.enter_context(db.session())
                    for _ in range(settings["concurrency"])
                ]
                if engine == "postgres":
                    for session in sessions:
                        session.autocommit = True
                key = (name, engine)
                if settings["cache"] == "warm" and key not in warmed:
                    for _ in range(settings["warmups"]):
                        outcome = timed(db, sessions[0], sql, expected)
                        if outcome["status"] != "ok":
                            LOG.warning(
                                "warmup_failed scenario=%s engine=%s status=%s",
                                name,
                                engine,
                                outcome["status"],
                            )
                    warmed.add(key)
                with ThreadPoolExecutor(max_workers=len(sessions)) as executor:
                    started_at = timestamp()
                    start = perf_counter()
                    jobs = [
                        executor.submit(timed, db, session, sql, expected)
                        for session in sessions
                    ]
                    samples = [job.result() for job in jobs]
                    seconds = perf_counter() - start
            write_json(
                checkpoint,
                {
                    "index": index,
                    "scenario": name,
                    "engine": engine,
                    "repetition": repetition,
                    "seconds": seconds,
                    "started_at": started_at,
                    "samples": samples,
                },
            )
            LOG.info(
                "batch_complete campaign=%s scenario=%s engine=%s repetition=%s",
                campaign_id,
                name,
                engine,
                repetition,
            )
    records = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    raw = []
    for batch in records:
        samples = batch["samples"]
        successful = sum(sample["status"] == "ok" for sample in samples)
        for worker, item in enumerate(samples):
            raw.append(
                {
                    "campaign_id": campaign_id,
                    "scenario": batch["scenario"],
                    "engine": batch["engine"],
                    "batch": batch["index"],
                    "repetition": batch["repetition"],
                    "worker": worker,
                    "started_at": batch["started_at"],
                    "batch_seconds": batch["seconds"],
                    "batch_success_qps": successful / batch["seconds"],
                    **item,
                }
            )
    ids = [item["query_id"] for item in raw if item.get("query_id")]
    if ids:
        db = Database("clickhouse", settings["timeout"], settings["threads"])
        try:
            telemetry = {}
            for start in range(0, len(ids), 500):
                telemetry.update(db.telemetry(ids[start : start + 500]))
            for item in raw:
                item.update(telemetry.get(item.get("query_id"), {}))
        except (
            OSError,
            ValueError,
            subprocess.SubprocessError,
            ClickHouseError,
        ) as error:
            LOG.warning(
                "server_metrics_unavailable engine=clickhouse error_type=%s",
                type(error).__name__,
            )
    write_json(root / "samples.json", raw)
    pl.from_dicts(raw, infer_schema_length=None).write_csv(root / "samples.csv")
    container = [read_json(path) for path in (root / "container").glob("*.json")]
    if container:
        container.sort(key=lambda item: item["timestamp"])
        write_json(root / "container-samples.json", container)
        pl.from_dicts(container).write_csv(root / "container-samples.csv")
    state["container_observations"] = {
        engine: {
            "samples": len(points),
            "peak_sampled_memory_bytes": max(
                item["docker_memory_bytes"] for item in points
            ),
            "peak_sampled_cpu_percent": max(
                item["docker_cpu_percent"] for item in points
            ),
        }
        for engine in settings["engines"]
        if (points := [item for item in container if item["engine"] == engine])
    }
    state["finished_at"] = timestamp()
    state["failed_samples"] = sum(item["status"] != "ok" for item in raw)
    write_json(metadata_path, state)
    return campaign_id
