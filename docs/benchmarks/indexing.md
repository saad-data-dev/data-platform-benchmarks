# Indexing in PostgreSQL

The same synthetic order items are enriched with order date and customer ID. Four logged heaps have a B-tree primary key on `item_id` and are populated in physical `order_day, item_id` order.

| Layout | Secondary index |
| --- | --- |
| `pk_only` | No secondary index |
| `btree_date` | B-tree on `order_day` |
| `btree_customer_date` | B-tree on `(customer_id, order_day)` |
| `brin_date` | BRIN on `order_day`, 16 pages per range |

The B-tree variants cover different predicate patterns. BRIN summarizes date ranges of heap pages and can benefit from the physical date ordering. PostgreSQL chooses the access path without forced scan settings.

## Run Quick

```bash
uv sync --locked
docker compose up -d --wait postgres
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(uv run dpb benchmark --suite indexing --data "$data")
uv run dpb report --campaign "$campaign"
docker compose stop postgres
```

Skip dataset generation if the manifest already exists. Quick supports 10,000–100,000 order items, with one warm-up and six measurements per strategy and scenario. Select workloads with `--scenarios` and vary the sample count with `--repetitions`. Every run creates an isolated PostgreSQL schema. Interrupted runs retain completed samples in their campaign directory. Start a new campaign to recreate each baseline.

## Workloads

- **Three-day range.** Count items and sum exact revenue for three dates.
- **Customer and date.** Aggregate one customer's line items over a calendar year.
- **Broad range.** Aggregate the calendar year across all customers.
- **Insert batch.** Insert new item IDs for a deterministic batch equal to 1% of the baseline.
- **Indexed date update.** Shift the date by one day for a deterministic 1% of rows.

Full table contents are compared before measurement. Each read response is verified against an exact result digest. Each write starts from a restored baseline and commits independently. Its affected-row count and complete table state are checked with bidirectional `EXCEPT ALL`. These checks cover missing rows, altered values and duplicate rows.

The timed boundary is client dispatch through result fetch for reads, and through commit for writes. Setup, restoration, ANALYZE, validation and planner instrumentation are measured separately or outside the timer. The benchmark records one secondary-index build per candidate and reports relation and index sizes. Raw read plans capture the actual access and buffer details. This is a warm local experiment with one client, no parallel gather workers, and no long-term bloat, autovacuum pressure, concurrent workloads or WAL measurement. The sample count supports descriptive Quick statistics.

Raw samples and plans are kept under `results/raw/<campaign>/`. The HTML report embeds separate read and write charts; PNG and SVG exports are also available.
