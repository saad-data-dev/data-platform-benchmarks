# Benchmark roadmap

| Status | Module | Proposed experiment |
| --- | --- | --- |
| Implemented | PostgreSQL vs ClickHouse | Compare analytical SQL, storage and load pathways with exact output validation. |
| Implemented | CSV vs Parquet | Compare exact scans, projections and order-range reads across CSV and three Parquet codec settings. |
| Implemented | Pandas vs Polars vs SQL | Compare four equivalent transformations, from prepared data through ordered Python output, and report preparation separately. |
| Implemented | Redis caching | Compare direct PostgreSQL reads against Redis cache-aside on a paired trace. Follow-up experiments can vary concurrency, writes and eviction. |
| Implemented | Full vs Incremental Loading | Compare transactional full refresh and incremental DML at three change rates with exact target-state validation. |
| Implemented | Partitioning | Compare an unpartitioned heap and monthly ranges with matching indexes, verified SQL results and pruning evidence. |
| Implemented | Indexing | Compare date B-tree, customer/date B-tree and date BRIN to a primary-key baseline for exact reads and writes. |
| Implemented | Superset Performance | Compare one dashboard with the chart cache disabled and warm, using exact result checks. Follow-up experiments can isolate rendering and SQL time, and vary concurrency. |

A module graduates from Planned after correctness tests, a real smoke campaign, a reproducible report with explicit limits, and a technical case study with evidence. The [suite design](postgres-vs-clickhouse.md) shows the first module's experimental controls.
