# Benchmark roadmap

| Status | Module | Proposed experiment |
| --- | --- | --- |
| Implemented | PostgreSQL vs ClickHouse | Compare analytical SQL, storage and load pathways with exact output validation. |
| Implemented | CSV vs Parquet | Compare exact scans, projections and order-range reads across CSV and three Parquet codec settings. |
| Implemented | Pandas vs Polars vs SQL | Compare four equivalent transformations, from prepared data through ordered Python output, and report preparation separately. |
| Implemented | Redis caching | Compare direct PostgreSQL reads against Redis cache-aside on a paired trace. Follow-up experiments can vary concurrency, writes and eviction. |
| Implemented | Full vs Incremental Loading | Compare transactional full refresh and incremental DML at three change rates with exact target-state validation. |
| Implemented | Partitioning | Compare an unpartitioned heap and monthly ranges with matching indexes, verified SQL results and pruning evidence. |
| Planned | Indexing | Vary index type and selectivity, and measure read, insert, build and storage overhead. |
| Planned | Superset Performance | Use synthetic dashboards, isolate rendering and query phases, and vary cache state and concurrency. |

A module graduates from Planned after correctness tests, a real smoke campaign, a reproducible report with explicit limits, and a technical case study with evidence. The [suite design](postgres-vs-clickhouse.md) shows the first module's experimental controls.
