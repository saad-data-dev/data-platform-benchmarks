# PostgreSQL partitioning on a warm analytical workload

Monthly ranges pruned the one-month query to one partition and the year query to twelve of twenty-four. For the year query, median client latency was 8.962 ms in the partitioned layout versus 10.212 ms in the single table. For the full-range aggregate, all partitions were visited and latency was 11.648 ms versus 9.985 ms. Both layouts returned identical results.

Evaluate the actual filter mix and compare against a representative index. This Quick isolates warm read behavior and relates it to execution plans. It leaves ingest, retention maintenance and concurrent traffic for follow-up experiments.

[Case study and evidence](README.md)
