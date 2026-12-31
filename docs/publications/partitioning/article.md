# When monthly PostgreSQL partitions change the work a query does

*By Saad El Fatine*

A date filter can give PostgreSQL two ways to avoid reading irrelevant rows. An indexed single table can seek to the matching date range. A partitioned table can exclude irrelevant children and then use the indexes or heaps within the remaining children. I compared those paths using 100,000 synthetic e-commerce order items.

Both layouts stored the same rows in date and item order and had the same primary-key columns. I partitioned one copy into 24 calendar months and retained the other as a single heap. The four queries counted rows and summed integer revenue for a day, a month, a year and the complete dataset. The benchmark checked row equivalence with an exact table comparison and verified all 96 timed responses. Timing was client wall time over an existing connection on warm inputs.

## Observe pruning and latency separately

The day and month queries scanned one partition each. Their median latencies were close to the single-table path. The year predicate scanned 12 partitions. Its median was 8.962 ms versus 10.212 ms for the single table. The separate execution plans reported 552 and 935 shared-buffer hits respectively, evidence of different access paths for the year-range query.

The query covering all dates visited all 24 partitions. It took 11.648 ms at the median compared with 9.985 ms on the single table. The partitioned layout stored 11.95 MB of table and index data, compared with 10.85 MB for the single layout. These observations combine planner and execution behavior, storage layout and measurement noise. One campaign cannot isolate each factor.

![Client latency across date scopes](figures/latency.png)

## Match partition boundaries to the workload

The useful comparison starts with actual date predicates and a realistic index. A single narrow range can already be inexpensive with a suitable index. Broad queries can fan out across the children that survive pruning. Retention policies, data ingestion and maintenance windows can also affect the design choice. This benchmark measures the read path and provides raw plans so the observed timings have concrete context.

The [case study](README.md) contains results, individual timings and a reproducible command sequence.
