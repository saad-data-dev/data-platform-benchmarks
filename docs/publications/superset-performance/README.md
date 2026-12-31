# Superset dashboard loading with and without the chart cache

Campaign `ffda9d2088d04b37874b6685f032d4d0` opened one three-chart Superset 5.0.0 dashboard 40 times over 100,000 synthetic order items in PostgreSQL 17.5. Each of the 20 trials paired one visit with the chart cache disabled and one visit served from a warm Redis chart cache.

| Client latency, median | Cache disabled | Warm cache | Change |
| --- | ---: | ---: | ---: |
| Dashboard visible | 2,273 ms | 1,935 ms | -15% |
| Chart API, revenue by month | 530 ms | 196 ms | -63% |
| Chart API, revenue by channel | 482 ms | 205 ms | -57% |
| Chart API, revenue by category | 488 ms | 198 ms | -59% |

The warm visit was faster in all 20 pairs. The median paired saving was 335 ms, ranging from 4 to 664 ms. All 40 visits succeeded, with 0 of 60 cache hits when disabled and 60 of 60 when warm. Every chart response matched the exact PostgreSQL result.

![Dashboard and chart API latency](figures/dashboard-latency.png)

## Limits

- One local browser visited one small dashboard serially. Concurrency, larger data and slower queries were not tested.
- PostgreSQL ran with 2 CPUs and 3 GiB, Redis with 1 CPU and 256 MiB. Superset and Chromium ran on the same host without limits.
- Superset 5.0 still writes results to Redis when a chart timeout is `-1`. A small local cache backend skips that write here. A stock deployment would behave differently.
- Chart API time includes Superset request handling and transfer, not only SQL. Chart requests overlap, so their times cannot be added together.

[Reproduction guide](../../benchmarks/superset-performance.md) (this campaign used `--repetitions 20`) · [Metadata](evidence/campaign.json) · [Visits](evidence/samples.csv) · [Summary](evidence/summary.csv) · [Paired comparison](evidence/paired-comparison.csv) · [Chart samples](evidence/chart-samples.csv) · [Chart statistics](evidence/chart-summary.csv)

[Long-form article](article.md) · [CTO and Data Engineering brief](executive-brief.md)
