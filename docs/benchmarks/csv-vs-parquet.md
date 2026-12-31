# CSV vs Parquet

This suite compares the same e-commerce `order_items` file as headerless CSV and as Parquet with no compression, Snappy, and Zstandard level 3. It uses PyArrow for both readers to hold the implementation layer constant. The input has five non-null signed 64-bit integer fields. No database or Docker connection is needed.

## Run Quick

```bash
uv sync --locked
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(uv run dpb benchmark --suite csv-vs-parquet --profile quick --data "$data")
uv run dpb report --campaign "$campaign"
```

If the dataset already exists, skip the generation command. The benchmark verifies the dataset manifest and file checksums. It converts the source CSV in bounded batches. Every Parquet variant has the same original row order, default row groups of 16,384 rows, and no dictionary encoding. Each variant includes file metadata in its storage footprint.

Use `dpb scenarios --suite csv-vs-parquet` to list the read workloads. Use `--scenarios projection,order-range` to select workloads, `--formats csv,parquet-zstd` to select variants, and `--row-group-size` to vary Parquet layout. Quick accepts 10,000–100,000 order items and Standard accepts 1–10 million. The large-run preflight applies at 10 million. Quick uses one warm-up and 20 repetitions per format and workload by default. `dpb resume <campaign>` resumes a run after measurement has begun, subject to source, host, settings and file validation. The file suite uses single-worker warm scans. It has no server timeout and does not offer Stress or cache-drop modes.

## Workloads and statistics

| Workload | Input | Output verified |
| --- | --- | --- |
| Full scan | All source rows and all five columns | Row count and exact ordered values |
| Projection | All source rows and the revenue column | Row count and exact ordered values |
| Order range | About 5% of contiguous order IDs | Order IDs and revenue for matching items |

The explicit Arrow schema also applies to CSV. All variants use the PyArrow dataset scanner with one thread and bounded batch buffering. The deterministic validation digest covers each projected column and its row order, independently of batch boundaries. Batches are normalized to little-endian integer bytes. Validation runs before timing, and all measured samples check their outputs again.

Read latency is elapsed scanner setup and batch delivery. End-to-end latency also covers digest computation. It excludes conversion, file hashing, and warm-ups. Default execution order is seeded and interleaved across formats and scenarios. File storage uses logical bytes from the filesystem. The CSV-to-file ratio reflects format representation plus compression, while the uncompressed-Parquet-to-file ratio compares Parquet variants with the same encoding setup. Ratios above one mean the denominator is smaller or faster, respectively.

These are operating-system warm-cache measurements with shared host load and no cache flush. Projection and range performance can reflect format features, parser work, decompression, physical clustering and row-group metadata. The benchmark does not instrument physical bytes read or prove that a specific row group was skipped. The Quick sample size supports descriptive medians. Its p95 and p99 are sparse.

## Artifacts

Campaign metadata, Parquet artifacts and raw JSON/CSV are in `results/raw/<campaign>/`. Latency summaries and storage tables in JSON/CSV are in `results/processed/<campaign>/`. The HTML report is standalone and includes storage, compression and latency charts. PNG and SVG are available in `results/charts/<campaign>/`.

[Reader and file metadata reference](https://arrow.apache.org/docs/python/dataset.html)

See the [measured case study](../publications/csv-vs-parquet/README.md) for the Quick campaign and its raw evidence.
