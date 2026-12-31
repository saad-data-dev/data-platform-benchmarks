# Measurement methodology

## Experimental unit

One campaign fixes the synthetic seed, item volume, layout, engine versions, hardware, settings and workload. Dataset manifests retain CSV SHA-256 hashes. A layout load gets a fresh namespace per attempt, and its receipt is replaced only after each selected engine has loaded and verified table row counts. Campaign metadata identifies the exact namespace and the source-file hashes. Transactions, Docker volumes and the database namespaces persist after a stop.

Run a single campaign at a time on an idle machine. Compose verifies matching configured CPU limits, memory limits, CPU sets and swap settings when both endpoints resolve to the managed containers. Shared host scheduling, storage and background processes still contribute variation. Native runs, external services and differing limits are observational. Even equal container quotas cannot equalize storage models, durability or protocol overhead.

## Workload and correctness

The 15 queries use exact integer cents and proleptic calendar dates. Ordered results are compared using an exact canonical digest that normalizes integer decimals and date representations. Validation runs before timed batches. Every response digest is checked after the latency timer stops. A comparison chart omits cells with failed samples. Single-engine runs still check against a within-engine reference digest.

Seeded random order shuffles scenario, engine and repetition batches. Fixed order uses scenario registration order within each repetition. Each engine/scenario receives its configured warm-ups once per uninterrupted warm run segment. With concurrency above one, a batch schedules one request per independent connection. Throughput counts successful requests per elapsed batch wall second, including scheduling and checks. The tests exercise intra-engine concurrency. Engines are measured in successive batches.

## Cache state

`--cache warm` runs validation followed by explicit warm-ups. OS cache residency can still change across queries. `--cache restart` restarts the managed engine before each one-client batch and waits for its health check. It approximates a cold engine process with uncontrolled Linux page cache and persistent engine files. Startup, transport setup and equivalence verification are outside the measurement interval. Verified OS-cold runs would require a dedicated host or VM, explicit cache preparation and independent verification. This suite performs no system-wide cache drops.

## Metrics and failure handling

| Metric | Boundary and interpretation |
| --- | --- |
| Client latency | Wall time from dispatch through fetch and driver decoding; excludes connection creation, warm-up and result hashing |
| Server execution | ClickHouse `system.query_log.query_duration_ms`; PostgreSQL per-query time is unavailable in this instrumentation |
| CPU and query memory | ClickHouse profile CPU counters when present and tracked query peak from `system.query_log`; PostgreSQL per-query values unavailable |
| Container CPU and memory | Optional Docker snapshots with `--container-sample-seconds`; process-wide peaks can be missed, CPU can exceed 100% with multiple cores |
| Ingestion | Native CSV transfer and table commit where applicable; throughput uses total rows divided by summed table times |
| Full load | Separate wall time for schema creation, ingestion, tuned indexes, maintenance and row-count checks |
| Storage | PostgreSQL total relation bytes including indexes and TOAST; ClickHouse active part bytes including metadata; excludes WAL, logs and inactive parts |
| Compression | CSV-to-table storage ratio for both engines; ClickHouse reports uncompressed/compressed payload ratio separately |
| Read bytes | ClickHouse query-log bytes read; a logical engine counter, not physical disk I/O |
| Failures | Error, timeout or exact-result mismatch; retained in raw samples and included in failure rates |

Server-side timeouts and ClickHouse HTTP read timeouts apply. PostgreSQL connect and statement timeouts apply; a broken network path can exceed a server statement timeout. Failed samples never contribute to latency distributions. Errors during setup or prevalidation abort the run. Once checkpoints exist, resume retains completed batches and their original timestamps, revalidates results and warms the remaining groups. It rejects drift in source, settings, engine configuration or key host fields. A resumed campaign spans multiple measurement segments.

NumPy uses linear interpolation for p50, p95 and p99. Reports give the minimum, maximum, mean, median, sample standard deviation and sample count. Standard deviation is unavailable with fewer than two successes. The reliability flags use 20 successful samples for p50 and 20 expected tail observations for p95 and p99, corresponding to 400 and 2,000 samples. These heuristics provide neither independence nor confidence intervals.

## Reporting

Artifacts live under `results/raw`, `results/processed`, `results/charts` and `results/reports`, grouped by campaign ID. HTML embeds PNG figures. Markdown links to the chart directory. To plot scalability, pass multiple `--campaign` flags to `dpb report`. The report only plots a scaling curve when volume differs and settings, seed, source, runtime versions, hardware and recorded allocations match. Replicates at the same volume appear as separate points. The latency ratio is PostgreSQL median divided by ClickHouse median. Inspect absolute times, failures, storage definitions and query shapes before interpreting a ratio.

References [Docker Compose resource configuration](https://docs.docker.com/reference/compose-file/services/), [ClickHouse system.query_log](https://clickhouse.com/docs/operations/system-tables/query_log), [PostgreSQL database size functions](https://www.postgresql.org/docs/17/functions-admin.html#FUNCTIONS-ADMIN-DBSIZE).
