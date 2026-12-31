# Monthly partitioning in PostgreSQL

Campaign `98930927d9074a9eb66daa54a78f3104` used 100,000 order items in PostgreSQL 17.5, running in rootless Docker with 2 CPUs and 3 GiB of memory. Both layouts had the same typed rows, insertion order and indexed columns. All 96 requests returned the expected results.

| Date scope | Monthly partitions scanned | Single table median | Partitioned median |
| --- | ---: | ---: | ---: |
| One day | 1 / 24 | 0.689 ms | 0.747 ms |
| One month | 1 / 24 | 2.002 ms | 1.958 ms |
| One year | 12 / 24 | 10.212 ms | 8.962 ms |
| All dates | 24 / 24 | 9.985 ms | 11.648 ms |

The year-range plan reported 552 shared-buffer hits for the partitioned table and 935 for the single table. Their measured relation and index footprints were 11,952,128 bytes and 10,854,400 bytes respectively. The day and month timings were close despite pruning. The client measured twelve requests per query and layout on warm data. Plans were captured separately.

![Median client latency by date scope](figures/latency.png)

[Reproduction guide](../../benchmarks/partitioning.md) · [Metadata](evidence/campaign.json) · [Requests](evidence/samples.csv) · [Execution plans](evidence/plans.json) · [Aggregates](evidence/summary.csv)

[Long-form article](article.md) · [CTO and Data Engineering brief](executive-brief.md)
