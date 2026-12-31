# PostgreSQL vs ClickHouse

The workload tests exact e-commerce analytics over six related tables.

| Table | Row count for volume `N` | Content |
| --- | --- | --- |
| Customers | max(1, floor(N/8)) | Region and customer segment |
| Products | max(1, floor(N/100)) | Category and price tiers |
| Orders | ceil(N/2) | Customer, date and channel |
| Order items | N | Order, product, quantity and revenue in cents |
| Payments | ceil(N/2) | One payment per order, equal to its line revenue |
| Events | N | Customer funnel event and date |

Generation emits headerless CSV in blocks of 65,536 rows. IDs and constraints are deterministic. A product-demand distribution and a skewed customer activity distribution create long tails. Weighted checkout channels, calendar growth, weekend patterns, seasonal peaks and varied quantities create workload differences. Events depict an independent aggregate funnel and do not claim to reconstruct actual sessions. The tests verify key uniqueness, foreign keys and payment totals, including odd numbers of order items. PostgreSQL also enforces foreign keys on load. ClickHouse uses the identical verified files and validates table counts.

| Profile | Order items | Warm-ups | Repetitions | Clients |
| --- | --- | --- | --- | --- |
| Quick | 10,000 or 100,000 recommended | 1 | 3 | 1 |
| Standard | 1 million or 10 million recommended | 2 | 20 | 1 |
| Stress | Up to 100 million | 2 | 30 | 4 |

The CLI accepts intermediate sizes within each profile. Benchmark Stress requires `--allow-stress`, a combined CPU, available RAM and project-disk preflight, and matching finite Compose CPU and memory allocations. Check Docker's data filesystem separately when it uses a different mount. Large generation and load need their own `--allow-large` flags. No CI or Make target starts Stress. Process namespaces can remain after a load failure. Record legitimate retention and handle any destructive cleanup separately.

## Query design

Use `dpb scenarios` to list the suite. The workloads are count, full column scan with a checksum aggregate, selective scan, holiday date range, aggregate statistics, channel groups, high-cardinality groups, sort, top-N, exact distinct count, one join, multiple joins, window ranking, monthly time series, and multi-join analytical ranking. The sort emits at most 10,000 rows. The high-cardinality query consumes the groups on the server and returns their count, sum and maximum. These choices keep result transfer bounded at all volumes and make the result shape part of the workload.

Date bucketing uses PostgreSQL's `date_trunc` cast to DATE and ClickHouse's `toStartOfMonth`. Exact distinct uses a DISTINCT subquery, avoiding an engine-configured approximate count. Monetary outputs use integer cents. PostgreSQL may return Decimal for BIGINT sums. ClickHouse may return fixed-width integers. The validator canonicalizes exact numerics and dates and rejects row-order differences. Sorting and ranking include tie-breakers. The generator uses lowercase ASCII labels and non-null join keys.

## Reference and tuned layouts

PostgreSQL uses heap tables, primary keys and foreign keys. ClickHouse uses MergeTree storage with the row identifier as the sorting key. The reference case preserves those native storage semantics and does not imply identical indexing or durability. Tuned PostgreSQL adds indexes on order dates and join keys. Tuned ClickHouse partitions orders by month and leads the fact sort key with product ID. ClickHouse uses two query threads by default. PostgreSQL Compose config allows one parallel gather worker alongside the leader, disables JIT and uses 256 MiB shared buffers. Planner choices remain engine-specific.

```bash
uv run dpb load --data "$data" --layout tuned
uv run dpb benchmark --data "$data" --layout tuned --scenarios date-range,top-n,complex
```

Read the [measurement methodology](../methodology/measurement.md) before comparing ratios across layouts or hosts.
