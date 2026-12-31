# PostgreSQL secondary indexes for a mixed workload

With 100,000 date-ordered order items, a date B-tree recorded a 0.94 ms median for a three-day range compared with 8.05 ms using only the primary key. A customer/date B-tree recorded 0.72 ms for its targeted filter compared with 9.14 ms at baseline. The BRIN secondary index occupied 24 KiB. The composite B-tree used 2.4 MB and recorded a 6.57 ms median insert batch versus 4.17 ms at baseline.

Use workload selectivity, physical locality and write frequency to assess these trade-offs. All 120 read and write samples produced the expected results. The experiment measures warm client latency and independent commits; it leaves long-term maintenance and concurrent autoscaling workloads for separate tests.

[Case study and evidence](README.md)
