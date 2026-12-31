import hashlib
import logging
import random
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import polars as pl
import pyarrow as pa
import pyarrow.csv as csv
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from data_platform_benchmarks.core.environment import host
from data_platform_benchmarks.core.model import TABLES, read_json, sha256, write_json
from data_platform_benchmarks.runners.campaign import (
    dataset_manifest,
    fingerprint,
    timestamp,
)

LOG = logging.getLogger(__name__)
COLUMNS = TABLES["order_items"]
SCHEMA = pa.schema([(name, pa.int64()) for name in COLUMNS])
FORMATS = {
    "csv": None,
    "parquet-none": "NONE",
    "parquet-snappy": "snappy",
    "parquet-zstd": "zstd",
}
REGISTRY = {
    "full-scan": "Read all five columns and all rows",
    "projection": "Read only revenue_cents for every row",
    "order-range": "Read two columns for a contiguous range covering about 5% of orders",
}


@dataclass(frozen=True)
class Scan:
    columns: tuple[str, ...]
    predicate: ds.Expression | None = None


def workloads(rows: int) -> dict[str, Scan]:
    orders = (rows + 1) // 2
    start = max(1, 2 * orders // 5)
    stop = start + max(1, orders // 20)
    return {
        "full-scan": Scan(COLUMNS),
        "projection": Scan(("revenue_cents",)),
        "order-range": Scan(
            ("order_id", "revenue_cents"),
            (ds.field("order_id") >= start) & (ds.field("order_id") < stop),
        ),
    }


def arrow_dataset(path: Path, variant: str) -> ds.Dataset:
    if variant == "csv":
        fmt = ds.CsvFileFormat(
            read_options=csv.ReadOptions(column_names=list(COLUMNS), use_threads=False),
            convert_options=csv.ConvertOptions(column_types=SCHEMA),
        )
        return ds.dataset(path, format=fmt, schema=SCHEMA)
    return ds.dataset(path, format="parquet")


def write_parquet(source: Path, target: Path, codec: str, row_group_size: int) -> None:
    scanner = arrow_dataset(source, "csv").scanner(use_threads=False)
    options = {"compression_level": 3} if codec == "zstd" else {}
    with pq.ParquetWriter(
        target, SCHEMA, compression=codec, use_dictionary=False, **options
    ) as writer:
        pieces = []
        remaining = row_group_size
        for batch in scanner.to_batches():
            offset = 0
            while offset < batch.num_rows:
                count = min(remaining, batch.num_rows - offset)
                pieces.append(batch.slice(offset, count))
                offset += count
                remaining -= count
                if remaining == 0:
                    writer.write_table(
                        pa.Table.from_batches(pieces, schema=SCHEMA),
                        row_group_size=row_group_size,
                    )
                    pieces.clear()
                    remaining = row_group_size
        if pieces:
            writer.write_table(
                pa.Table.from_batches(pieces, schema=SCHEMA),
                row_group_size=row_group_size,
            )


def scan(path: Path, variant: str, workload: Scan) -> dict:
    start = perf_counter()
    scanner = arrow_dataset(path, variant).scanner(
        columns=list(workload.columns),
        filter=workload.predicate,
        use_threads=False,
        batch_size=32_768,
        batch_readahead=1,
        fragment_readahead=1,
    )
    batches = iter(scanner.to_batches())
    read_seconds = perf_counter() - start
    hashes = [hashlib.sha256() for _ in workload.columns]
    rows = 0
    while True:
        start = perf_counter()
        batch = next(batches, None)
        read_seconds += perf_counter() - start
        if batch is None:
            break
        rows += batch.num_rows
        for array, digest in zip(batch.columns, hashes, strict=True):
            if array.type != pa.int64() or array.null_count:
                raise ValueError("Expected non-null int64 order items")
            values = array.to_numpy(zero_copy_only=True)
            digest.update(values.astype("<i8", copy=False).tobytes())
    combined = hashlib.sha256(str(rows).encode())
    for name, digest in zip(workload.columns, hashes, strict=True):
        combined.update(name.encode())
        combined.update(digest.digest())
    return {
        "rows": rows,
        "sha256": combined.hexdigest(),
        "read_ms": 1000 * read_seconds,
    }


def validate_files(state: dict) -> None:
    for variant, file in state["files"].items():
        path = Path(file["path"])
        if path.stat().st_size != file["bytes"] or sha256(path) != file["sha256"]:
            raise ValueError(f"Campaign file changed: {variant}")


def file_campaign(directory: Path, settings: dict, resume: str | None = None) -> str:
    cid = resume or uuid4().hex
    root = Path("results/raw") / cid
    metadata = root / "campaign.json"
    if resume:
        state = read_json(metadata)
        if state.get("finished_at"):
            raise ValueError("This campaign has already finished")
        if state["source"] != fingerprint() or state["settings"] != settings:
            raise ValueError("Cannot resume: source or settings changed")
        now = host()
        for key in (
            "os",
            "python",
            "cpu_model",
            "logical_cpus_available",
            "MemTotal",
            "packages",
        ):
            if now[key] != state["hardware"][key]:
                raise ValueError(f"Cannot resume: host {key} changed")
        state["resumed_at"].append(timestamp())
    else:
        manifest = dataset_manifest(directory)
        source = directory / "order_items.csv"
        root.mkdir(parents=True, exist_ok=False)
        artifacts = root / "files"
        artifacts.mkdir()
        files = {}
        for variant in dict.fromkeys(["csv", *settings["formats"]]):
            codec = FORMATS[variant]
            path = source if codec is None else artifacts / f"{variant}.parquet"
            conversion_seconds = None
            row_groups = None
            if codec is not None:
                start = perf_counter()
                write_parquet(source, path, codec, settings["row_group_size"])
                conversion_seconds = perf_counter() - start
                row_groups = pq.read_metadata(path).num_row_groups
            files[variant] = {
                "path": str(path),
                "codec": codec,
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
                "row_groups": row_groups,
                "conversion_seconds": conversion_seconds,
            }
        csv_bytes = files["csv"]["bytes"]
        uncompressed = files.get("parquet-none", {}).get("bytes")
        for variant, file in files.items():
            file["csv_to_file_ratio"] = csv_bytes / file["bytes"]
            file["uncompressed_parquet_to_file_ratio"] = (
                uncompressed / file["bytes"]
                if uncompressed and variant != "csv"
                else None
            )
        state = {
            "id": cid,
            "started_at": timestamp(),
            "settings": settings,
            "source": fingerprint(),
            "hardware": host(),
            "dataset": str(directory),
            "manifest": manifest,
            "files": files,
            "resumed_at": [],
        }
    validate_files(state)
    queries = workloads(state["manifest"]["order_items"])
    validation = {}
    for name in settings["scenarios"]:
        expected = None
        validation[name] = {}
        for variant in state["files"]:
            result = scan(Path(state["files"][variant]["path"]), variant, queries[name])
            signature = {"rows": result["rows"], "sha256": result["sha256"]}
            if expected is None:
                expected = signature
            if signature != expected:
                raise ValueError(f"File results differ: {name} / {variant}")
            validation[name][variant] = signature
    if resume and state["validation"] != validation:
        raise ValueError("Cannot resume: scan validation changed")
    state["validation"] = validation
    write_json(metadata, state)
    jobs = list(
        enumerate(
            (name, variant, repetition)
            for repetition in range(settings["repetitions"])
            for name in settings["scenarios"]
            for variant in settings["formats"]
        )
    )
    if settings["order"] == "random":
        random.Random(settings["order_seed"]).shuffle(jobs)
    warmed = set()
    for index, (name, variant, repetition) in jobs:
        checkpoint = root / "batches" / f"{index:06}.json"
        if checkpoint.exists():
            continue
        path = Path(state["files"][variant]["path"])
        key = (name, variant)
        if key not in warmed:
            for _ in range(settings["warmups"]):
                scan(path, variant, queries[name])
            warmed.add(key)
        sample = {
            "campaign_id": cid,
            "scenario": name,
            "format": variant,
            "batch": index,
            "repetition": repetition,
            "started_at": timestamp(),
        }
        start = perf_counter()
        try:
            result = scan(path, variant, queries[name])
            expected = validation[name][variant]
            sample.update(
                result,
                status="ok"
                if all(result[k] == v for k, v in expected.items())
                else "mismatch",
            )
        except (OSError, ValueError, pa.ArrowException) as error:
            sample.update(status="error", error_type=type(error).__name__)
        sample["client_ms"] = 1000 * (perf_counter() - start)
        write_json(checkpoint, sample)
    validate_files(state)
    samples = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    write_json(root / "samples.json", samples)
    pl.from_dicts(samples, infer_schema_length=None).write_csv(root / "samples.csv")
    state.update(
        finished_at=timestamp(),
        failed_samples=sum(row["status"] != "ok" for row in samples),
    )
    write_json(metadata, state)
    LOG.info("file_campaign_complete campaign=%s samples=%s", cid, len(samples))
    return cid
