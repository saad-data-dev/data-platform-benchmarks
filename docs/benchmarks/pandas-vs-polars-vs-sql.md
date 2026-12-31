# Pandas vs Polars vs SQL

This suite compares Pandas eager transformations, Polars lazy transformations, and PostgreSQL analytical SQL on the same checksummed e-commerce CSV dataset. Quick accepts 10,000–100,000 order items, uses one warm-up and 20 repetitions by default, and measures one approach at a time in reproducibly randomized order.

## Run Quick

```bash
uv sync --locked
docker compose up -d --wait postgres
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(POLARS_MAX_THREADS=1 uv run dpb benchmark --suite pandas-vs-polars-vs-sql --data "$data" --profile quick)
uv run dpb report --campaign "$campaign"
docker compose stop postgres
```

Reuse the existing dataset if its manifest is present. This benchmark loads PostgreSQL into a unique schema without requiring a `dpb load` receipt. Use `dpb scenarios --suite pandas-vs-polars-vs-sql` to list workloads. `--scenarios`, `--repetitions`, `--warmups`, `--order`, `--order-seed`, and PostgreSQL `--timeout` allow controlled variations. Existing measurements can be resumed with `dpb resume <campaign>` after a checkpoint, provided the source, configuration, data and available PostgreSQL schema match the campaign.

## Equivalent transformations

| Scenario | Exact output |
| --- | --- |
| Filter and project | Item IDs and revenue for quantity above one, sorted by item ID |
| Product grouping | Number of items and exact revenue in integer cents per product ID |
| Join and roll up | Items joined to orders and products, counted and summed by channel and category |
| Window ranking | First ten orders per channel by date and order ID, with exact positions and deterministic ties |

All three methods validate the same complete sorted output for every scenario before timing. The benchmark canonicalizes PostgreSQL integer-valued decimals and native Python integers before hashing. The hash is checked again after each measurement. Result rows, timeouts, failures, and source and settings fingerprints are preserved in raw samples and campaign metadata.

## Measurement boundaries

Input preparation parses and validates row counts for six Pandas or Polars DataFrames. PostgreSQL preparation is CSV COPY and commit, with primary and foreign keys, ANALYZE and row-count checks. Preparation is measured once per approach and reported separately. On resume, Python inputs are prepared again; the validated PostgreSQL schema is reused.

Timed transformations start with prepared data and finish when the full result is available as a Python list of tuples. Pandas uses eager operations. Polars includes lazy planning and collection. PostgreSQL includes server work, loopback transport and driver fetch on an open connection. Connection creation, input preparation, warm-up, and digest computation are outside each timed sample. PostgreSQL parallel gather workers are disabled in the measured session. The campaign records the Polars thread pool size and Compose allocation. Pandas and Polars share the host Python process, while PostgreSQL has a separate server with container limits.

These are warm-input, client-wall-clock observations. They cover distinct but relevant execution paths. The measured times include Python result materialization, and the initial preparation time has one observation for each approach. Use sample counts and tail flags when reading the latency statistics. The [measurement methodology](../methodology/measurement.md) gives the common percentile definitions.
