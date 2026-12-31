# Three analytical transformation paths on the same e-commerce data

**Measured 31 December 2026 UTC.** Campaign `23430124e94649dab74f0b2d1cb9ad5b` used Pandas 2.2.3, Polars 1.30.0 and PostgreSQL 17.5. The source had 100,000 order items and 313,500 rows across six tables. The clients ran on Linux with an Intel Core i5-8350U. PostgreSQL ran in local rootless Docker with 2 CPUs and 3 GiB of memory. The Polars pool had one thread and PostgreSQL parallel gather workers were disabled for the measured connection.

| Transformation | Exact rows | Pandas | Polars | PostgreSQL SQL |
| --- | ---: | ---: | ---: | ---: |
| Filter and project | 11,541 | 4.33 ms | 2.47 ms | 14.05 ms |
| Group by product | 1,000 | 5.61 ms | 2.13 ms | 18.14 ms |
| Join and roll up | 18 | 53.69 ms | 13.59 ms | 61.45 ms |
| Window ranking | 30 | 22.02 ms | 17.06 ms | 73.25 ms |

Values are median client latency from transformation dispatch through full materialization as Python tuples. Each cell contains 20 successful samples. The twelve cells produced 240 samples with zero failures and exact ordered data equivalence.

Input preparation was measured separately, once per approach. Pandas took 0.314 s and Polars took 0.045 s to parse and validate typed frames. PostgreSQL took 3.427 s for a fresh schema load with constraints, commits, ANALYZE and count checks. Prep timings compare those corresponding workflows.

![Median client latency for the four transformations](figures/latency.png)

Polars recorded the lowest median in each workload in this campaign. It built a lazy plan over in-process prepared data. The PostgreSQL client timing includes execution and transport from the Docker database over the loopback connection. Resource boundaries and execution models differ. These observations describe this dataset, query shape and output materialization contract. The percentile samples are too sparse for reliable tail estimates.

[Reproduction guide](../../benchmarks/pandas-vs-polars-vs-sql.md) · [Campaign metadata](evidence/campaign.json) · [Raw samples](evidence/samples.csv) · [Latency statistics](evidence/summary.csv) · [Preparation timing](evidence/preparation.csv) · [Figures](figures/)

## Publication drafts

- [Long-form article](article.md)
- [LinkedIn English](linkedin-en.md)
- [LinkedIn French](linkedin-fr.md)
- [CTO and Data Engineering brief](executive-brief.md)
