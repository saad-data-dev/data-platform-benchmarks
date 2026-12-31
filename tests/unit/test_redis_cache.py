import json

import pytest

from data_platform_benchmarks.reporting.redis_cache import summarize_cache
from data_platform_benchmarks.runners.redis_cache import (
    HOT_KEYS,
    request,
    request_trace,
)


class FakeRedis:
    def __init__(self):
        self.values = {}
        self.expirations = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, *, ex):
        self.values[key] = value
        self.expirations[key] = ex
        return True


def test_trace_is_seeded_and_balances_locality():
    trace = request_trace(1250, 200, 42, 0)
    cold = [key for key in trace if key > HOT_KEYS]
    assert trace == request_trace(1250, 200, 42, 0)
    assert trace != request_trace(1250, 200, 42, 1)
    assert len(trace) == 200
    assert len(cold) == len(set(cold)) == 40
    assert all(1 <= key <= 1250 for key in trace)


def test_miss_populates_ttl_hit_skips_postgres_and_bypass_ignores_redis():
    redis = FakeRedis()
    queries = []

    def lookup(customer):
        queries.append(customer)
        return (7, 5000)

    common = (lookup, redis, "trial", 31, 15)
    miss = request(*common, "redis-cache", (7, 5000))
    hit = request(*common, "redis-cache", (7, 5000))
    bypass = request(*common, "postgres-only", (7, 5000))
    assert [item["cache_state"] for item in (miss, hit, bypass)] == [
        "miss",
        "hit",
        "bypass",
    ]
    assert len({item["result_sha256"] for item in (miss, hit, bypass)}) == 1
    assert queries == [31, 31]
    assert redis.expirations["trial:31"] == 15
    redis.values["trial:31"] = json.dumps([7, 5001])
    assert request(*common, "redis-cache", (7, 5000))["status"] == "mismatch"


def test_hit_rate_excludes_lookup_errors_and_bypasses():
    samples = [
        ("redis-cache", "hit", "ok", False),
        ("redis-cache", "miss", "ok", True),
        ("redis-cache", "lookup_error", "error", False),
        ("postgres-only", "bypass", "ok", True),
    ]
    totals, trials = summarize_cache(
        [
            {
                "trial": 0,
                "mode": mode,
                "cache_state": state,
                "status": status,
                "db_attempted": db,
                "client_ms": 1.0,
            }
            for mode, state, status, db in samples
        ],
        "test",
    )
    baseline, cached = [row for row in totals if "cache_state" not in row]
    assert baseline["hit_rate_pct"] is None
    assert cached["hit_rate_pct"] == pytest.approx(50)
    assert cached["lookup_errors"] == cached["failures"] == 1
    assert sum(row["requests"] for row in trials) == 4
