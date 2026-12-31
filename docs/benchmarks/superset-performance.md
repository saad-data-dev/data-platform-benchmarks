# Superset dashboard performance

The suite provisions an isolated, local Apache Superset instance and an authenticated dashboard with three visible tables. The charts read PostgreSQL views for monthly revenue, revenue by sales channel, and revenue by product category. The results are validated against direct SQL for every browser visit.

## Run Quick

```bash
make superset-sync
make cache-start
uv run dpb generate --rows 100000 --seed 42
data=datasets/ecommerce-v1-100000-42
campaign=$(uv run --extra superset dpb benchmark --suite superset-performance --data "$data")
uv run dpb report --campaign "$campaign"
make cache-stop
```

Skip generation when reusing a verified dataset. Quick accepts 10,000–100,000 order items. Install Google Chrome or Chromium locally, or run `uv run --extra superset playwright install chromium` to use Playwright's Chromium. Set `DPB_CHROME` to select an explicit browser binary. Superset listens only on loopback, on port 18088 by default. Use `DPB_SUPERSET_PORT` when that port is already in use. PostgreSQL and Redis use the existing local Compose cache profile.

Superset's application and its dependencies are locked independently under `infrastructure/superset` because its Python version differs from the benchmark CLI's. The benchmark starts a single Gunicorn worker and a fresh SQLite metadata store, uses a synthetic administrator and secret generated for the campaign, and shuts down Superset when finished. The PostgreSQL source schema remains isolated. Redis cache keys use a per-campaign prefix and expire. Interrupted runs retain finished samples and application logs. Run a fresh campaign to rebuild the dashboard and warm cache.

## Compare cache policies

The browser reuses the same authenticated dashboard and opens a fresh browser context per sample. The workload overrides Superset's chart data cache timeout through the chart API. A timeout of `-1` disables that chart data cache; the warm policy uses a 300-second TTL. Superset 5.0 bypasses cache reads for `-1` but still writes the result to Redis without an expiry. The local `chart_cache.ChartCache` backend skips that write, so the disabled path measures no chart cache work. A stock Superset deployment would also pay for the write. The runner checks the campaign's Redis keys: none after the disabled preflight, and exactly three expiring keys after the warm preflight and at the end. Each measured visit verifies the returned cache flags and compares the exact chart values with PostgreSQL reference results. The warm case populates the cache before recording measurements. Other application and metadata caches use the same configuration.

Dashboard latency starts with navigation and stops when all three tables appear with data. The benchmark separately records the browser's HTTP chart request window, from request start to response completion. That window includes server work and response transfer. It does not isolate PostgreSQL execution or frontend rendering by itself. Charts can load concurrently.

Quick runs are serial, paired and use fresh browser contexts to limit browser cache reuse. The first mode is seeded and the order alternates across trials. Login, provisioning, data loading and browser startup are outside the timed boundary. Other frontend workloads, concurrent users, larger dashboards and asynchronous workers need separate experiments. Consult the raw metadata for the exact browser and runtime versions.

The report includes dashboard-opening latencies, chart-request latencies in separate charts, and verified Redis hit counts. Raw browser and result data are in `results/raw/<campaign>/`. Per-chart samples are also available under `results/processed/<campaign>/`.

[Superset cache configuration](https://superset.apache.org/docs/configuration/cache/)
