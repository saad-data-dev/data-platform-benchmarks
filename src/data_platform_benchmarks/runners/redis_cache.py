import json
import logging
import os
import random
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import polars as pl
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from data_platform_benchmarks.connectors.database import Database
from data_platform_benchmarks.core.environment import host, resources
from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.runners.campaign import (
    dataset_manifest,
    digest,
    fingerprint,
    is_timeout,
    timestamp,
)

LOG = logging.getLogger(__name__)
MODES = ("postgres-only", "redis-cache")
DESCRIPTION = {"customer-summary": "Look up order count and line revenue by customer"}
HOT_KEYS = 16
SQL = """SELECT count(DISTINCT o.order_id), COALESCE(sum(i.revenue_cents), 0)::bigint
         FROM {db}.orders o JOIN {db}.order_items i ON i.order_id = o.order_id
         WHERE o.customer_id = %s"""
Answer = tuple[int, int]


def request_trace(customers: int, count: int, seed: int, trial: int) -> list[int]:
    rng = random.Random(f"{seed}:{trial}")
    cold_count = count // 5
    cold = rng.sample(range(HOT_KEYS + 1, customers + 1), cold_count)
    trace = cold + rng.choices(range(1, HOT_KEYS + 1), k=count - cold_count)
    rng.shuffle(trace)
    return trace


def request(
    source: Callable[[int], Answer],
    redis: Redis,
    prefix: str,
    customer: int,
    ttl: int,
    mode: str,
    expected: Answer,
) -> dict:
    cache_state = "bypass" if mode == "postgres-only" else "lookup_error"
    db_attempted = False
    start = perf_counter()
    try:
        if mode == "redis-cache":
            key = f"{prefix}:{customer}"
            value = redis.get(key)
            if value is None:
                cache_state = "miss"
                db_attempted = True
                result = source(customer)
                if not redis.set(
                    key, json.dumps(result, separators=(",", ":")), ex=ttl
                ):
                    raise RuntimeError("Redis did not store the cache entry")
            else:
                cache_state = "hit"
                decoded = json.loads(value)
                if (
                    not isinstance(decoded, list)
                    or len(decoded) != 2
                    or any(type(item) is not int for item in decoded)
                ):
                    raise ValueError("Unexpected Redis cache payload")
                result = tuple(decoded)
        else:
            db_attempted = True
            result = source(customer)
        elapsed = (perf_counter() - start) * 1000
        return {
            "client_ms": elapsed,
            "status": "ok" if result == expected else "mismatch",
            "cache_state": cache_state,
            "db_attempted": db_attempted,
            "result_sha256": digest([result]),
        }
    except Exception as error:
        return {
            "client_ms": (perf_counter() - start) * 1000,
            "status": "timeout" if is_timeout(error) else "error",
            "error_type": type(error).__name__,
            "cache_state": cache_state,
            "db_attempted": db_attempted,
        }


def redis_campaign(directory: Path, settings: dict) -> str:
    manifest = dataset_manifest(directory)
    cid = uuid4().hex
    root = Path("results/raw") / cid
    started_at = timestamp()
    customers = manifest["tables"]["customers"]["rows"]
    traces = [
        request_trace(customers, settings["requests"], settings["order_seed"], trial)
        for trial in range(settings["repetitions"])
    ]
    namespace = f"dpb_{uuid4().hex[:12]}"
    db = Database("postgres", settings["timeout"], 1)
    redis_port = int(os.getenv("DPB_REDIS_PORT", "16379"))
    with Redis(
        host="127.0.0.1",
        port=redis_port,
        password=os.getenv("DPB_REDIS_PASSWORD", "dpb_local_redis"),
        socket_connect_timeout=min(settings["timeout"], 10),
        socket_timeout=settings["timeout"],
        retry=Retry(NoBackoff(), 0),
        protocol=2,
    ) as cache:
        cache.ping()
        cache_config = cache.config_get(
            "maxmemory", "maxmemory-policy", "appendonly", "save"
        )
        redis_state = {
            "version": cache.info("server")["redis_version"],
            "port": redis_port,
            "settings": cache_config,
            "allocation": resources("redis"),
        }
        db.load(namespace, directory, manifest, "tuned")
        db_state = {
            **db.metadata(namespace),
            "allocation": resources("postgres"),
            "namespace": namespace,
            "layout": "tuned",
            "session_max_parallel_workers_per_gather": 0,
        }
        with db.session() as session:
            session.autocommit = True
            with session.cursor() as cursor:
                cursor.execute("SET max_parallel_workers_per_gather = 0")

            def lookup(customer: int) -> Answer:
                with session.cursor() as cursor:
                    cursor.execute(SQL.format(db=namespace), (customer,))
                    row = cursor.fetchone()
                if row is None:
                    raise RuntimeError("Aggregate returned no row")
                return row[0], row[1]

            expected = {
                customer: lookup(customer)
                for customer in sorted({key for trace in traces for key in trace})
            }
            # Validate the direct query, miss/refill and hit paths under an independent key prefix.
            prefix = f"dpb:cache:{cid}:validation"
            checked = (traces[0][0], traces[0][-1])
            for customer in dict.fromkeys(checked):
                for mode, state in (
                    ("postgres-only", "bypass"),
                    ("redis-cache", "miss"),
                    ("redis-cache", "hit"),
                ):
                    observed = request(
                        lookup,
                        cache,
                        prefix,
                        customer,
                        settings["ttl"],
                        mode,
                        expected[customer],
                    )
                    if observed["status"] != "ok" or observed["cache_state"] != state:
                        raise ValueError(
                            f"Cache path validation failed for {mode}/{state}"
                        )
            state = {
                "id": cid,
                "started_at": started_at,
                "dataset": str(directory),
                "manifest": manifest,
                "settings": settings,
                "source": fingerprint(),
                "hardware": host(),
                "postgres": db_state,
                "redis": redis_state,
                "validated_keys": len(expected),
                "reference_sha256": digest(
                    [(key, *value) for key, value in expected.items()]
                ),
            }
            write_json(root / "campaign.json", state)
            modes = list(MODES)
            if settings["order"] == "random":
                random.Random(settings["order_seed"]).shuffle(modes)
            for trial, trace in enumerate(traces):
                for _ in range(settings["warmups"]):
                    for customer in dict.fromkeys(trace):
                        lookup(customer)
                sequence = (
                    modes[::-1]
                    if settings["order"] == "random" and trial % 2
                    else modes
                )
                trial_samples = []
                for stage, mode in enumerate(sequence):
                    for index, customer in enumerate(trace):
                        result = request(
                            lookup,
                            cache,
                            f"dpb:cache:{cid}:trial:{trial}",
                            customer,
                            settings["ttl"],
                            mode,
                            expected[customer],
                        )
                        trial_samples.append(
                            {
                                "campaign_id": cid,
                                "trial": trial,
                                "stage": stage,
                                "request_index": index,
                                "customer_id": customer,
                                "mode": mode,
                                **result,
                            }
                        )
                write_json(root / "batches" / f"{trial:06}.json", trial_samples)
                LOG.info(
                    "redis_trial_complete campaign=%s trial=%s requests=%s",
                    cid,
                    trial,
                    len(trial_samples),
                )

    samples = [
        sample
        for checkpoint in sorted((root / "batches").glob("*.json"))
        for sample in read_json(checkpoint)
    ]
    write_json(root / "samples.json", samples)
    pl.from_dicts(samples, infer_schema_length=None).write_csv(root / "samples.csv")
    state.update(
        finished_at=timestamp(),
        failed_samples=sum(sample["status"] != "ok" for sample in samples),
    )
    write_json(root / "campaign.json", state)
    return cid
