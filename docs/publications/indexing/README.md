# B-tree and BRIN indexes for PostgreSQL order items

Campaign `a0807d2cf1334585a7d7f30f63a7164b` used 100,000 synthetic order items on PostgreSQL 17.5 in local Docker with 2 CPUs and 3 GiB of memory. The four layouts used identical rows and a B-tree primary key on item ID. Heap rows were inserted in date order.

| Workload | Primary key only | Date B-tree | Customer/date B-tree | Date BRIN |
| --- | ---: | ---: | ---: | ---: |
| Three-day range | 8.046 ms | 0.936 ms | 8.274 ms | 1.240 ms |
| Customer and date | 9.136 ms | 8.191 ms | 0.718 ms | 6.763 ms |
| Broad date range | 10.945 ms | 9.997 ms | 10.726 ms | 8.707 ms |
| Insert 1,000 rows | 4.165 ms | 5.830 ms | 6.572 ms | 4.359 ms |
| Update 1,000 dates | 16.531 ms | 17.354 ms | 20.015 ms | 16.817 ms |
| Secondary index size | — | 720,896 bytes | 2,400,256 bytes | 24,576 bytes |
| Secondary index build | — | 25.62 ms | 48.96 ms | 15.07 ms |

The table reports client latency medians from six samples per workload and layout, plus one secondary-index build observation. All 120 samples succeeded. Each write committed and its complete table matched the expected state. Separate execution plans show the date B-tree used for the narrow date filter, the compound B-tree used for the customer/date filter, and the BRIN used in bitmap scans for date filters.

![Read latency by strategy](figures/read-latency.png)

The observed results describe a warm, serial workload on date-ordered data. Insertion order, selectivity and updates that erode date locality can affect BRIN performance. Index build time and write latency measure distinct costs. Longer retention, concurrent workloads and WAL volume need separate measurements.

[Reproduction guide](../../benchmarks/indexing.md) · [Metadata](evidence/campaign.json) · [Raw requests](evidence/samples.csv) · [Plans](evidence/plans.json) · [Latency statistics](evidence/summary.csv) · [Index sizes and build times](evidence/indexes.csv)

[Long-form article](article.md) · [CTO and Data Engineering brief](executive-brief.md)
