# When analytical query latency changes with data volume

- **Author:** Saad El Fatine
- **Measured:** 31 December 2026, UTC
- **Engines:** PostgreSQL 17.5 and ClickHouse 25.3.3.42
- **Host:** Intel Core i5-8350U, 8 logical CPUs, approximately 14 GiB RAM, Linux
**Workload:** the reference layout over deterministic e-commerce data, seed 42

## Question and setup

How do client latency and table footprint change between 10,000 and 100,000 order items across 15 query shapes? The experiment used native services on the same shared Linux host, with ClickHouse configured for two query threads and a 4 GiB server memory cap. PostgreSQL used 256 MiB shared buffers, JIT disabled and up to one parallel gather worker. CPU and memory allocations were unpaired. The measurements describe this host and these settings.

Both engines consumed identical checksummed CSV files. All 15 scenario outputs matched at both volumes, and every measured response matched its validation digest. The Quick profile ran one warm-up and three measured repetitions for each engine and scenario. It randomized batch order with seed 42. Each main campaign recorded 90 successful requests and zero errors.

## Measured observations

Median client latency in milliseconds, including full response decoding.

| Query | PG at 10k | CH at 10k | PG at 100k | CH at 100k |
| --- | ---: | ---: | ---: | ---: |
| Count | 1.209 | 2.502 | 7.076 | 2.061 |
| Full scan | 1.600 | 3.260 | 11.675 | 5.624 |
| Date range | 1.080 | 3.390 | 4.585 | 3.777 |
| High-cardinality grouping | 5.582 | 3.892 | 53.737 | 11.219 |
| Multiple joins | 10.369 | 11.511 | 95.864 | 31.860 |
| Window ranking | 7.485 | 3.953 | 88.539 | 14.181 |
| Complex analytic query | 10.033 | 14.653 | 80.766 | 45.078 |

PostgreSQL had the lower observed median on 12 of 15 scenarios at 10,000 rows. ClickHouse had the lower median on 14 of 15 scenarios at 100,000 rows. At the larger volume, PostgreSQL reported 26.22 MiB of table storage and ClickHouse reported 3.56 MiB of active parts. These definitions cover different structures and exclude server-wide artifacts such as WAL and logs.

The 100,000-item load ingested 313,500 rows across six tables. Table transfer and commit timing yielded approximately 82,500 rows/s for PostgreSQL and 1.74 million rows/s for ClickHouse. PostgreSQL enforced relational constraints. ClickHouse loaded CSV into MergeTree and verified the imported row counts. The results characterize these ingestion paths.

A two-client check at 10,000 items measured count and complex analysis under repeated concurrent batches. All 16 requests matched the validated output. The complex-query batch throughput was approximately 149.5 successful queries/s for PostgreSQL and 86.9 for ClickHouse. Each cell had only two batches. This is a concurrency smoke check.

![Median client latency across the 15 scenarios at 100,000 order items](figures/latency.png)

## Interpretation and limits

Client and protocol costs can be a large share of short queries. Scaling effects can be stronger for scans, sorts and grouped aggregations. The shift between the two volumes is consistent with those mechanisms. It does not quantify their individual contributions. The different physical layouts, constraint enforcement, background work, shared host scheduling and warm Linux page cache also affect these results.

Three repetitions support describing the observed medians. Tail percentiles are sparse and unsuitable for service-level objectives. The native run provides ClickHouse server CPU, duration and tracked peak memory where reported. PostgreSQL per-query telemetry was unavailable. Two points describe a change with volume and do not establish a scaling law.

## Evidence and reproduction

| Order items | Campaign | Evidence |
| --- | --- | --- |
| 10,000 | `c8f332e1619645f89c803d9bceff700e` | [Metadata](evidence/10000/campaign.json) · [Requests](evidence/10000/samples.csv) · [Statistics](evidence/10000/summary.csv) |
| 100,000 | `534a364a748d42dc9e19b5d45f0b8137` | [Metadata](evidence/100000/campaign.json) · [Requests](evidence/100000/samples.csv) · [Statistics](evidence/100000/summary.csv) |
| 10,000, two clients | `80f3446d3a824220a4ba37c3c950693b` | [Metadata](evidence/10000-concurrent/campaign.json) · [Requests](evidence/10000-concurrent/samples.csv) · [Statistics](evidence/10000-concurrent/summary.csv) |

Follow the [native reproduction recipe](../methodology/native-reference.md) for the measured setup. The [Compose quick start](../../README.md#quick-start) runs the same analytical workload under a controlled container configuration. See [memory](figures/memory.svg), [storage](figures/storage.svg), [latency ratios](figures/ratio.svg) and the [two-volume scaling figure](figures/scaling.svg).
