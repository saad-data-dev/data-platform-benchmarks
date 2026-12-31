# Partitioning in PostgreSQL

The suite compares a single PostgreSQL heap and a table with 24 monthly range partitions. The workload uses synthetic order items enriched with the order date. Both layouts receive the same rows in the same order and use B-tree primary keys on `(order_day, item_id)`. The partitioned table uses the same key on each leaf. No secondary indexes are added.

```bash
uv sync --locked
docker compose up -d --wait postgres
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(uv run dpb benchmark --suite partitioning --data "$data")
uv run dpb report --campaign "$campaign"
docker compose stop postgres
```

If the dataset already exists, skip generation. Quick accepts 10,000–100,000 order items. Use `--scenarios one-day,all-dates` to select queries. By default, each layout and query receives one warm-up and twelve measurements. Runs use distinct PostgreSQL schemas and leave database volumes intact.

Every query counts line items and sums integer revenue. Predicates cover a single day, November 2024, the whole of 2024, and the complete two-year dataset. The suite checks table contents with bidirectional `EXCEPT ALL`, validates cross-layout query equality before timing, and checks each timed result against the validated digest. All measured requests reuse a connection, with PostgreSQL query parallelism disabled, partition pruning enabled, and randomized execution order.

Separate untimed `EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)` runs record relations with executed scan nodes, plus shared-buffer hits and reads. These counters are distinct from physical disk I/O. Shared reads can be served by the OS cache. Storage includes each queried heap and its indexes, summed over leaves for the partitioned layout. The raw plans and samples are kept under `results/raw/<campaign>/`. The report and high-resolution chart compare response time, storage and observed partition traversal.

The experiment describes two warm, serial layouts on one host. Partitioning can reduce the number of relations visited by selective time predicates. A query without a usable date restriction can visit every partition. Partition maintenance, retention management, ingest costs and concurrent queries are outside this benchmark.
