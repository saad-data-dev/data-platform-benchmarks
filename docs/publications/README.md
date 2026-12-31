# Publication material

The drafts use the 31 December 2026 native Quick campaigns. The [case study](postgres-vs-clickhouse-case-study.md) links to raw evidence, provenance and the reproduction recipe. Copy-ready charts in [figures](figures/) include PNG at 300 DPI and editable SVG exports. The scaling figure is available in SVG here and in both formats in the generated local report.

- [Technical case study](postgres-vs-clickhouse-case-study.md)
- [Long-form article for Medium or DEV Community](postgres-vs-clickhouse-article.md)
- [CTO and Data Engineering brief](executive-brief.md)

The publication drafts are covered by the repository's [Apache License 2.0](../../LICENSE).

A separate [Docker Compose validation campaign](evidence/10000-compose/campaign.json) recorded 90 successful requests under matched container limits. It is outside the native comparison used by the publication drafts. The [raw Docker observations](evidence/10000-compose/container-samples.csv) contain one CPU and memory snapshot per engine.

The [CSV vs Parquet publication kit](csv-vs-parquet/README.md) contains the measured storage, compression and scan results and reuse-ready charts.

The [Pandas vs Polars vs SQL publication kit](pandas-vs-polars-vs-sql/README.md) contains the verified results, preparation timings, reusable figures and drafts.

The [Redis caching publication kit](redis-caching/README.md) includes paired latencies, hit and miss counts and figures.

The [Full vs Incremental Loading publication kit](full-vs-incremental/README.md) includes the measured load times, change counts, figure and drafts.

The [PostgreSQL Partitioning publication kit](partitioning/README.md) includes verified results, plans and charts.

The [PostgreSQL Indexing publication kit](indexing/README.md) includes read and write results, query plans and construction costs.

The [Superset Performance publication kit](superset-performance/README.md) includes dashboard and chart request timings, paired results and drafts.
