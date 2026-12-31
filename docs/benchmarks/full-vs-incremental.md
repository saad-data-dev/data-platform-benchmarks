# Full vs Incremental Loading

Compare two PostgreSQL loading strategies on the same synthetic `order_items` dataset. Each starts from the original indexed target and ends at an identical expected snapshot. The benchmark uses one client and logged tables with a primary key.

| Scenario | Inserts | Updates | Deletes | Total changed rows relative to the baseline |
| --- | ---: | ---: | ---: | ---: |
| Light | 1% | 1% | 1% | 3% |
| Medium | 5% | 5% | 5% | 15% |
| Heavy | 10% | 10% | 10% | 30% |

Rates are exact at 10,000 and 100,000 rows. The deterministic change set rekeys removed rows as inserts and adds 100 cents to the revenue of a disjoint group of existing rows. The single-table workload treats the fact table as the replication target. Related tables and payment reconciliation are outside its scope.

## Run Quick

```bash
uv sync --locked
docker compose up -d --wait postgres
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(uv run dpb benchmark --suite full-vs-incremental --data "$data")
uv run dpb report --campaign "$campaign"
docker compose stop postgres
```

Reuse the dataset if it already exists. Quick supports 10,000–100,000 items. Use `--scenarios light,heavy` to select cases. The defaults are one validation warm-up and eight timed samples per strategy and scenario. Every campaign gets its own PostgreSQL schema. Existing schemas and volumes are preserved. The campaign checkpoints record individual samples. Start a new campaign to reproduce an interrupted load from clean starting states.

## Measurement boundary

PostgreSQL prepares both a full snapshot and three delta relations before measurements start. Each sample restores and analyzes its baseline target outside the timer. The full strategy uses `TRUNCATE` then `INSERT SELECT`. The incremental strategy uses `DELETE`, `UPDATE` and `INSERT SELECT` in a single transaction. Client time includes dispatch, database work and commit. A bidirectional `EXCEPT ALL` comparison verifies exact row equivalence outside the timer, including checks for missing and duplicate rows. Affected-row counts are also checked.

Focus on the destination application step. Extracting source snapshots, computing deltas, transfer cost, concurrent locking, WAL volume and long-running table bloat require separate experiments. PostgreSQL can choose different access paths as change rates grow. The benchmark reports the observed break-even range only when the measured results show one. Tail percentiles have low sample support in the Quick profile.

The report includes change counts, individual durations, aggregate statistics and a per-scenario latency chart.
