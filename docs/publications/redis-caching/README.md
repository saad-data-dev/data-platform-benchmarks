# Redis cache-aside for customer summaries

**Measured 31 December 2026 UTC.** Campaign `6e6bd6ecfa2a4d63b50e2eb0a4f67739` replayed four paired traces over 100,000 synthetic order items and 12,500 customers. PostgreSQL 17.5 ran in a rootless Docker container with 2 CPUs and 3 GiB of memory. Redis 8.0.5 ran as a native loopback service with a 64 MiB cache and persistence disabled. Docker registry TLS failures prevented using the planned Redis container for the measured run.

| Mode | Requests | Matches | Cache hit rate | Median client latency | p95 client latency | PostgreSQL attempts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| PostgreSQL only | 800 | 800 | — | 0.998 ms | 4.998 ms | 800 |
| Redis cache-aside | 800 | 800 | 72.0% | 0.124 ms | 1.527 ms | 224 |

Redis served **576 hits** and recorded **224 misses**. Three timings describe the observed paths: 0.093 ms for a hit at the median, 0.759 ms for a miss, and 0.998 ms for the direct baseline over the complete trace. Misses use a different subset of customers from the direct baseline. The same reference SQL answers verify every request in both modes. The p95 estimates use 800 observations per full mode; requests share keys and trials.

![Median client latency by mode and cache outcome](figures/latency.png)

This is a local, serial, read-only test using fresh Redis key prefixes, a warm PostgreSQL connection and 80% of requests drawn from 16 frequent keys. The improvement depends on access locality, SQL query cost, serialization, and network round trips. Writes, invalidation, eviction pressure and concurrent access need separate experiments.

[Suite and reproduction guide](../../benchmarks/redis-caching.md) · [Metadata](evidence/campaign.json) · [Raw requests](evidence/samples.csv) · [Latency summaries](evidence/summary.csv) · [Hit and miss statistics](evidence/cache-outcomes.csv) · [Results by trial](evidence/trials.csv)

## Docker reproduction

Campaign `fa3b3f97406e437f984560a8d5419d9a` replayed the same four traces with PostgreSQL 17.5 and Redis 7.4.9 in rootless Docker. The effective limits were 2 CPUs and 3 GiB for PostgreSQL, and 1 CPU and 256 MiB for Redis. All 1,600 requests returned the same result digests in the same order, with the same cache outcomes as the native Redis run.

| Mode | Median client latency | p95 client latency | Cache hits / lookups |
| --- | ---: | ---: | ---: |
| PostgreSQL only | 1.012 ms | 5.221 ms | — |
| Redis cache-aside | 0.227 ms | 1.917 ms | 576 / 800 (72.0%) |

Docker Hub downloads failed during TLS negotiation. The official Redis OCI index, Linux amd64 manifest and layers were retrieved through the Google registry mirror, checked against their digests and imported into the local Docker image store. The Compose image pin was preserved. The native and Docker runs also used different Redis versions, so their latency differences cannot be attributed to containerization alone.

[Docker campaign metadata](evidence/docker/campaign.json) · [Mode summaries](evidence/docker/summary.csv) · [Trial outcomes](evidence/docker/trials.csv)

## Publication drafts

- [Long-form article](article.md)
- [CTO and Data Engineering brief](executive-brief.md)
