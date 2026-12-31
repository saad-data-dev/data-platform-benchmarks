# CSV and Parquet on synthetic e-commerce data

**Measured 31 December 2026 UTC.** Campaign `29dcb3725ce442f6b0b8512e5634a0be` scanned 100,000 synthetic order items on Linux using PyArrow 20.0.0. The Intel Core i5-8350U host ran one scan at a time with warm caches, 20 measured repetitions per cell and 7 row groups per Parquet file. All 240 samples succeeded. The four formats returned matching digests for each workload.

| Format | Bytes | Median full scan | Median projection | Median order-range scan |
| --- | ---: | ---: | ---: | ---: |
| CSV | 2,208,822 | 16.44 ms | 8.32 ms | 10.86 ms |
| Parquet, uncompressed | 4,007,080 | 2.47 ms | 1.34 ms | 1.40 ms |
| Parquet, Snappy | 1,233,984 | 3.03 ms | 1.53 ms | 1.84 ms |
| Parquet, Zstandard 3 | 458,635 | 3.01 ms | 1.75 ms | 1.73 ms |

Zstandard occupied 20.8% of the CSV size and 11.4% of the uncompressed Parquet size. Uncompressed Parquet delivered the lowest median for all three read workloads in this campaign and used the most storage.

These timings reflect the warm-cache PyArrow path on one host and one dataset shape. CSV represents the measured small integers using compact variable-length text. Uncompressed Parquet stores the same fields with fixed-width integer payloads. Codec effects can vary with data distributions, dictionary encoding, row-group size, filesystem and cache state. The range query returned 5,000 order items. Physical disk I/O and exact pruning activity were outside the instrumentation.

![Median scan latency for the measured file variants](figures/read-latency.png)

[Suite and reproduction guide](../../benchmarks/csv-vs-parquet.md) · [Campaign metadata](evidence/campaign.json) · [Raw measurements](evidence/samples.csv) · [Aggregate times](evidence/summary.csv) · [Storage results](evidence/storage.csv) · [Reusable figures](figures/)

## Publication drafts

- [Long-form article](article.md)
- [LinkedIn English](linkedin-en.md)
- [LinkedIn French](linkedin-fr.md)
- [CTO and Data Engineering brief](executive-brief.md)
