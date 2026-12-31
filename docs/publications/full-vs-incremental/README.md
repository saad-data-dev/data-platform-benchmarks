# Full refresh and incremental loading in PostgreSQL

Campaign `79337085b8044c0aa760ffaa71c5dd93` used 100,000 synthetic order items. PostgreSQL 17.5 ran locally in Docker with 2 CPUs and 3 GiB of memory. Both loading strategies started from a restored baseline and committed a transaction against a logged fact table with a primary key.

| Changed rows | Full refresh median | Incremental median |
| ---: | ---: | ---: |
| 3% | 242.53 ms | 38.04 ms |
| 15% | 232.96 ms | 63.49 ms |
| 30% | 277.63 ms | 105.58 ms |

All 48 timed samples produced the expected complete target snapshot. Each cell has eight repetitions. Inserts, updates and deletes each account for one third of the change volume. A fresh snapshot also contains exactly 100,000 rows.

![Median committed load latency by change rate](figures/latency.png)

Latency covers the application and commit of already staged data. Incremental application had the lower observed median at the three tested rates. The experiment covers a warm local database, with a serial client and no concurrent readers. Source extraction, change capture and transfer are separate steps that can affect end-to-end cost.

[Reproduction guide](../../benchmarks/full-vs-incremental.md) · [Campaign metadata](evidence/campaign.json) · [Individual samples](evidence/samples.csv) · [Latency statistics](evidence/summary.csv)

[Long-form article](article.md) · [CTO and Data Engineering brief](executive-brief.md)
