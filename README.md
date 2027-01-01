# Data Platform Benchmarks

[![CI](https://github.com/saad-data-dev/data-platform-benchmarks/actions/workflows/quick.yml/badge.svg?branch=main)](https://github.com/saad-data-dev/data-platform-benchmarks/actions/workflows/quick.yml) · [Portfolio case study](https://saadelfatine.com/en/projects/data-platform-benchmarks/)

### Selected measured result

![CSV and Parquet file sizes for the measured formats](docs/publications/csv-vs-parquet/figures/storage.png)

*100,000 synthetic order items, identical schema: Zstandard Parquet occupied 458,635 bytes versus 2,208,822 bytes for CSV (79% less storage). See the [full case study](docs/publications/csv-vs-parquet/README.md) for methodology and limitations.*

An independent benchmark suite by **Saad El Fatine** for evaluating data-platform choices under documented conditions. It tests how query shape, data volume, physical layout and resource limits influence ingestion, storage and analytical workloads.

The eight implemented suites compare analytical databases, file formats, transformation engines, Redis caching, loading strategies, PostgreSQL partitioning, indexing and Superset dashboards over synthetic e-commerce data. They verify exact result equivalence before timing, record individual measurements and render standalone reports. The dataset and report artifacts can be generated locally on Linux.

## Architecture

```mermaid
flowchart LR
  CLI["dpb CLI"] --> G["Seeded e-commerce generator"]
  G --> F["Chunked CSV + checksums"]
  F --> L["Engine adapters and isolated loads"]
  L --> P["PostgreSQL"]
  L --> C["ClickHouse"]
  Q["Shared SQL scenario registry"] --> V["Equivalence validation"]
  P --> V
  C --> V
  V --> R["Warm-up, scheduling and measurements"]
  R --> D["Campaign metadata and checkpoints"]
  D --> E["Aggregates, reports and figures"]
```

Python and uv provide the runtime and lockfile. NumPy generates the data, SQLAlchemy and native connectors handle database access, and Polars exports samples. Pandas, Matplotlib and Seaborn produce reports and figures. PyArrow checks CSV types and referential integrity in tests. Docker Compose provides the controlled Linux deployment. Pytest, Ruff and GitHub Actions validate the project. Redis provides the cache for the caching experiments.

## Quick start

Use Linux with Docker Engine and Compose v2, Git, and uv. Allow at least 8 GiB of available RAM for the default container limits (3 GiB each) and the host, and 10 GiB of free local disk for dependencies, images and Quick runs. From the repository root:

```bash
uv sync --locked
uv run dpb doctor
uv run dpb infrastructure start

uv run dpb generate --dataset ecommerce --rows 10000 --seed 42
data=datasets/ecommerce-v1-10000-42
uv run dpb load --data "$data" --engines postgres,clickhouse
campaign=$(uv run dpb benchmark --suite postgres-vs-clickhouse --profile quick --data "$data")
uv run dpb report --campaign "$campaign" --format all
uv run dpb infrastructure stop
```

Open `results/reports/<campaign>/report.html`. PNG and SVG figures are under `results/charts/<campaign>/`. Results and datasets are excluded from version control. The stop command preserves the database volumes.

To change ports or credentials, start from [the environment template](.env.example). For an allocation override, run `uv run dpb infrastructure start --cpus 2 --memory 3g`. Check health with `uv run dpb infrastructure status` and list queries with `uv run dpb scenarios`. Use `--scenarios count,complex --engines postgres,clickhouse` to select the workload, `--concurrency 4` for multiple clients per engine, or `--container-sample-seconds 2` to sample whole-container CPU and memory. Recover a partially completed measurement run with `uv run dpb campaigns` and `uv run dpb resume <campaign>`. See the [suite usage and SQL notes](docs/benchmarks/postgres-vs-clickhouse.md).

## Latest measured results

The Docker Compose validation on 31 December 2026 completed **90 of 90 requests** across 15 equivalent scenarios at 10,000 order items. Both containers passed their health checks. The effective cgroup limits were 2 CPUs and 3 GiB of memory per engine. Median client latency for the complex analytical query was **8.95 ms** on PostgreSQL and **15.47 ms** on ClickHouse. [Campaign metadata](docs/publications/evidence/10000-compose/campaign.json) · [Individual requests](docs/publications/evidence/10000-compose/samples.csv) · [Aggregate results](docs/publications/evidence/10000-compose/summary.csv).

The two-volume native experiment used a different runtime. On 31 December 2026, PostgreSQL 17.5 and ClickHouse 25.3.3.42 returned equivalent results for all 15 scenarios at 10,000 and 100,000 order items. Both Quick campaigns completed all 90 measured requests. At 100,000 items, high-cardinality grouping took **53.74 ms** in PostgreSQL and **11.22 ms** in ClickHouse (median client latency). These are observations from a shared native Linux host with unpaired resources and three repetitions per scenario and engine.

![Median client latency by scenario at 100,000 order items](docs/publications/figures/latency.png)

See the [technical case study](docs/publications/postgres-vs-clickhouse-case-study.md) for both volumes, individual requests, measurement provenance and reusable figures.

The [CSV vs Parquet suite](docs/benchmarks/csv-vs-parquet.md) compares local file size, compression and exact warm-cache scans with PyArrow. It runs without database services. At 100,000 order items, the measured Zstandard Parquet file occupied **458,635 bytes** versus **2,208,822 bytes** for CSV. The median full scan was **3.01 ms** versus **16.44 ms**. The [file benchmark case study](docs/publications/csv-vs-parquet/README.md) includes all 240 samples, settings and figures.

The [Pandas vs Polars vs SQL suite](docs/benchmarks/pandas-vs-polars-vs-sql.md) verified four exact transformations on 100,000 order items. The [case study](docs/publications/pandas-vs-polars-vs-sql/README.md) includes all 240 samples and separates input preparation from transform-and-fetch latency.

The [Redis caching suite](docs/benchmarks/redis-caching.md) recorded a **72% hit rate** on paired traces and reduced PostgreSQL attempts from 800 to 224. The [Redis case study](docs/publications/redis-caching/README.md) includes the native run and a Docker replay with identical requests and cache outcomes.

The [Full vs Incremental Loading suite](docs/benchmarks/full-vs-incremental.md) compares three change rates, from 3% to 30%. The [case study](docs/publications/full-vs-incremental/README.md) includes all 48 validated measurements.

The [PostgreSQL Partitioning suite](docs/benchmarks/partitioning.md) compares a single table with 24 monthly partitions and equivalent indexes. The [case study](docs/publications/partitioning/README.md) includes 96 exact result checks and actual execution plans.

The [PostgreSQL Indexing suite](docs/benchmarks/indexing.md) compares B-tree and BRIN strategies across reads and committed writes. The [case study](docs/publications/indexing/README.md) includes 120 verified samples, plans and index costs.

The [Superset Performance suite](docs/benchmarks/superset-performance.md) compares dashboard loading with the chart cache disabled and warm. The [case study](docs/publications/superset-performance/README.md) includes 40 validated visits and separate chart request timings.

## Methodology

The volume refers to `order_items`. Quick covers 10,000–100,000 rows, Standard covers 1–10 million, and Stress supports up to 100 million. Stress requires an explicit opt-in and matching Docker resource allocations. Generation and loading of 10 million or more order items also need a capacity check and explicit opt-in. The repository ships no large datasets.

Both engines execute equivalent ordered result sets. The primary timing spans query dispatch through response decoding. Server telemetry and storage measurements retain engine-specific definitions. The reference layout uses primary identifiers and the engines’ native storage models. Tuned measurements use separate schemas and campaign metadata. The [methodology](docs/methodology/measurement.md) explains cache boundaries, failures, ratios and how to read the sample counts.

## Benchmark roadmap

| Module | Status | Scope |
| --- | --- | --- |
| PostgreSQL vs ClickHouse | Implemented | Analytical SQL, ingestion and storage |
| CSV vs Parquet | Implemented | Read cost, projection, codecs and compression |
| Pandas vs Polars vs SQL | Implemented | Equivalent transformations and materialization |
| Redis caching | Implemented | Paired cache-aside and direct reads, hit rate and latency |
| Full vs Incremental Loading | Implemented | Transactional full refresh and delta application |
| Partitioning | Implemented | Monthly PostgreSQL range pruning, latency and storage |
| Indexing | Implemented | B-tree and BRIN read latency, build size and write cost |
| Superset Performance | Implemented | Dashboard and chart request latency with and without the chart cache |

See the [roadmap](docs/benchmarks/roadmap.md) for proposed experimental design and completion gates.

## Contributing

Run `make lint test` locally and `make integration` with both services running. See [CONTRIBUTING.md](CONTRIBUTING.md) for extension points and reporting requirements. The project is distributed under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.

Author [Saad El Fatine on LinkedIn](https://www.linkedin.com/in/saad-el-fatine/)
