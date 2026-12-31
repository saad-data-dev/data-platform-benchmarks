# PostgreSQL vs ClickHouse for analytical SQL

On one Linux host, the observed latency ranking shifted between 10,000 and 100,000 order items. With 100,000 items, high-cardinality grouping measured 53.74 ms median in PostgreSQL and 11.22 ms in ClickHouse. The measured table footprint was 26.22 MiB and 3.56 MiB respectively. The two engines produced equivalent results in all 15 query scenarios. Both main Quick campaigns recorded zero failures across 180 timed requests.

For architecture decisions, consider the query mix, desired ingestion semantics, and deployment footprint together. The experiment observed different performance profiles at small and larger volumes. It used native engines with unpaired allocations and three repetitions per scenario. Treat the results as evidence for prioritizing a controlled follow-up, with production-like volumes and matched resource limits, before making a platform commitment.

[Case study, figures and raw evidence](postgres-vs-clickhouse-case-study.md)
