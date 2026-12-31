# Redis caching for analytical lookups

In four paired Quick trials, Redis cache-aside delivered a 72% hit rate and reduced PostgreSQL attempts from 800 to 224. Median end-to-end latency moved from 0.998 ms to 0.124 ms, while p95 moved from 4.998 ms to 1.527 ms. Both modes returned the same verified customer summaries on all 1,600 requests.

The experiment used serial read-only access, frequent repeated keys and local services. Estimate benefit using representative access patterns and compare full-path latency, cache hit rates and load on the primary database. Account for invalidation and concurrency when testing production behavior.

[Case study and evidence](README.md)
