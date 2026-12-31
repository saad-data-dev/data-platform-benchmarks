# Redis caching

This benchmark measures local client latency for an indexed PostgreSQL customer summary, with an optional Redis cache-aside path. Every answer contains the order count and exact line revenue in cents for one customer. Both paths use the same synthetic e-commerce dataset and the same SQL on a cache miss.

## Run Quick

```bash
uv sync --locked
make cache-start
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(uv run dpb benchmark --suite redis-caching --profile quick --data "$data")
uv run dpb report --campaign "$campaign"
make cache-stop
```

If the dataset is already generated, skip the generation command. The benchmark verifies its manifest and loads a new PostgreSQL namespace using the tuned schema. The tuned layout provides indexes on customer and order lookup keys. The Compose `cache` profile adds Redis on local port 16379. Its allocation is 1 CPU and 256 MiB by default, with Redis limiting its in-memory dataset to 64 MiB using `noeviction`. Redis persistence is disabled and its data directory is ephemeral. Local connection settings are in the example environment file.

Quick accepts 10,000–100,000 order items. Defaults are four paired trials, 200 requests in each mode per trial, a 300-second Redis TTL and one PostgreSQL warm-up. Use `--requests`, `--ttl`, `--repetitions`, `--warmups`, `--order` and `--order-seed` to vary the experiment. Interrupted campaigns retain completed trial records. Re-run to create a fresh set of paired trials.

## Paired comparison

The direct mode queries PostgreSQL for every request. In cache-aside mode, the client gets the Redis key, queries PostgreSQL on a miss and writes an expiring value. The Redis path records failures explicitly. Both modes replay the same customer IDs in the same order within a trial. Seeded random order chooses the first mode, then the modes alternate across trials to balance first and second position. Each trial uses a cold Redis key prefix and warm PostgreSQL. The benchmark uses TTLs for its own keys and leaves existing keys intact.

By default, 160 requests per trial come from a pool of 16 frequently requested keys. The other 40 requests each target a distinct customer outside that pool. A hot key's first request can miss, so the hit rate is a measured quantity. Before timing, the benchmark computes the indexed SQL reference for each key in the trace and exercises the bypass, miss and hit paths. During measurement it verifies each observed result against its reference, including on cache hits.

## Metrics and limits

The primary metric is client wall time. On a miss it includes the Redis GET, SQL query and response decoding, and Redis fill. The report separates hit and miss latency, counts database attempts, and gives the cache hit rate as hits divided by completed lookups. It counts lookup errors and failed requests separately. The baseline has no lookup denominator. Timed requests exclude setup, PostgreSQL warm-up and the result digest.

These measurements describe serial read-only traffic and the given key locality and TTL. Different locality, concurrency, write traffic, invalidation and cache eviction can affect both latency and hit rates. A hot, frequently repeated key can cost a different amount to compute in PostgreSQL than a rarely requested key. Use the paired mode totals for the overall comparison. Read the separate hit and miss distributions as descriptive subsets.

Raw requests and metadata are in `results/raw/<campaign>/`. Summary, cache outcomes and trial counts are in `results/processed/<campaign>/`. The report is available as Markdown and standalone HTML, with PNG and SVG charts for latency and cache hit rate.

[Redis cache-aside documentation](https://redis.io/docs/latest/develop/use-cases/cache-aside/redis-py/)

## Reproduce with an existing native Redis

The campaign metadata records the Redis version, port, persistence and memory policy. For the native setup, use Redis 8.0.5 and start a dedicated instance bound to loopback on the recorded port. Give the benchmark the same local password you pass to that instance as `DPB_REDIS_PASSWORD`.

```bash
export DPB_REDIS_PORT=26380
export DPB_REDIS_PASSWORD=dpb_local_redis
redis-server --bind 127.0.0.1 --port "$DPB_REDIS_PORT" \
  --requirepass "$DPB_REDIS_PASSWORD" --save '' --appendonly no \
  --maxmemory 64mb --maxmemory-policy noeviction
```

Keep that server running while you execute the benchmark commands from another terminal with the same exported variables. Start PostgreSQL using `docker compose up -d --wait postgres`. Stop the dedicated native instance after the run.
