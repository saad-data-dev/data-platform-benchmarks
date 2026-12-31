# Benchmarking PostgreSQL and ClickHouse when the workload has room to grow

*By Saad El Fatine*

Picking a database for analytics often starts with the wrong unit of comparison. The decision is usually about a workload that has to return specific answers, fit a storage budget and meet a latency target. A single aggregate or a large difference in an isolated chart tells you little about the rest of that workload. I built Data Platform Benchmarks to make these comparisons reproducible and explicit about what was measured.

## Start with answers both systems can agree on

The first suite models an e-commerce activity stream with customers, products, orders, order items, payments and events. The headline volume is the number of order items. A dataset with 100,000 order items contains 313,500 rows across the six tables. The generator creates these relationships without keeping the complete dataset in memory. Every payment equals the sum of its order lines, and every foreign key resolves to a generated parent. Order demand is skewed across customers and products, with seasonal peaks in the two-year calendar.

PostgreSQL receives the data through COPY. ClickHouse receives the same checksum-verified CSV through its HTTP ingestion path. Both tablesets use their native storage layout. PostgreSQL has explicit primary and foreign keys. ClickHouse uses MergeTree ordered by the row identifier.

The SQL suite includes scalar counts, scans, date predicates, groupings, sorting, ranking and joins. Revenue is represented in integer cents. Where dialects differ, such as bucketing by month, the validator checks equivalent calendar dates. Ordered rows are serialized into an exact digest. That check runs before the first timed request and again after each measured response.

## Report the measurement boundary

I timed elapsed wall time from dispatch to a fully decoded response on an open connection. This captures query planning and execution, data movement and driver decoding from a client's perspective. The benchmark records each request, tracks timeouts and failures, and keeps engine and container telemetry separate. ClickHouse supplied server query-log metrics in these runs. The instrumented setup did not supply equivalent PostgreSQL per-query memory, CPU or server timings.

Both main campaigns used a single client at a time, one warm-up and three measured repetitions per engine and query. The two engines ran as native processes on the same shared Linux laptop, with PostgreSQL 17.5 and ClickHouse 25.3.3.42. There were no matching container quotas. A result under those conditions is a local observation. Tail latency promises require far more observations and enough experimental control to characterize variance.

## Volume changed the observed ranking

At 10,000 order items, PostgreSQL recorded the lower median on 12 of the 15 scenarios. At 100,000 order items, ClickHouse recorded the lower median on 14. The high-cardinality grouping query illustrates the change. Its PostgreSQL median rose from 5.58 ms to 53.74 ms. The ClickHouse median rose from 3.89 ms to 11.22 ms. The complex query went from 10.03 ms versus 14.65 ms at the small volume to 80.77 ms versus 45.08 ms at the larger volume, in PostgreSQL and ClickHouse order.

![Observed latency ratios at 100,000 order items](figures/ratio.png)

These results are consistent with a workload where fixed overhead matters at small volumes and differences in execution and storage become more visible as more data is processed. The experiment did not isolate which mechanism caused a given gap. Different protocols, planner choices, caches and background activity could move the same query in either direction.

Storage showed a separate trade-off. At 100,000 order items PostgreSQL reported 26.22 MiB of relations and indexes, while ClickHouse reported 3.56 MiB of active parts. That is useful for estimating per-table footprint in this workload. It does not cover every byte needed for logs, backups, replication or an operational deployment.

## Use the experiment to narrow an architecture decision

Start from the questions the system will answer and check the outputs. Keep latency, ingestion and storage as separate outcomes. Capture settings and provenance at each run so the next engineer can compare like with like. When a workload includes both serving and batch analytics, measure each path and preserve the constraints the application actually depends on.

For a follow-up on this workload, the same suite can run with matched Docker CPU and memory quotas, more repetitions and both reference and tuned layouts. A multi-volume run can help distinguish a local crossover in the observed medians from a more stable pattern. The [technical case study](postgres-vs-clickhouse-case-study.md) includes the sample data, reproducible settings and all figures.

The reproducible starting point is a 10,000-item Quick campaign. The case study reports two volumes and a separate two-client smoke check. Both main campaigns returned 90 valid measured results.
