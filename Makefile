UV ?= uv
ROWS ?= 10000
SEED ?= 42
DATA ?= datasets/ecommerce-v1-$(ROWS)-$(SEED)
CAMPAIGN ?=
DPB = $(UV) run dpb

.PHONY: sync lint test integration doctor start status stop generate load quick files-quick pipelines-quick cache-start cache-stop redis-quick loading-quick partitioning-quick indexing-quick superset-sync superset-quick report charts
sync:
	$(UV) sync --locked
lint:
	$(UV) run ruff check .
	$(UV) run ruff format --check .
test:
	$(UV) run pytest -m 'not integration'
integration:
	DPB_INTEGRATION=1 $(UV) run pytest -m integration
doctor:
	$(DPB) doctor
start:
	$(DPB) infrastructure start
status:
	$(DPB) infrastructure status
stop:
	$(DPB) infrastructure stop
generate:
	$(DPB) generate --rows $(ROWS) --seed $(SEED)
load:
	$(DPB) load --data "$(DATA)"
quick:
	$(DPB) benchmark --data "$(DATA)" --profile quick
files-quick:
	$(DPB) benchmark --suite csv-vs-parquet --data "$(DATA)" --profile quick
pipelines-quick:
	POLARS_MAX_THREADS=1 $(DPB) benchmark --suite pandas-vs-polars-vs-sql --data "$(DATA)" --profile quick
cache-start:
	docker compose --profile cache up -d --wait postgres redis
cache-stop:
	docker compose --profile cache stop postgres redis
redis-quick:
	$(DPB) benchmark --suite redis-caching --data "$(DATA)" --profile quick
loading-quick:
	$(DPB) benchmark --suite full-vs-incremental --data "$(DATA)" --profile quick
partitioning-quick:
	$(DPB) benchmark --suite partitioning --data "$(DATA)" --profile quick
indexing-quick:
	$(DPB) benchmark --suite indexing --data "$(DATA)" --profile quick
superset-sync:
	$(UV) sync --locked --extra superset
	UV_PROJECT_ENVIRONMENT="$(CURDIR)/.superset-venv" $(UV) sync --locked --project infrastructure/superset
superset-quick:
	$(UV) run --extra superset dpb benchmark --suite superset-performance --data "$(DATA)" --profile quick
report:
	$(DPB) report --campaign "$(CAMPAIGN)"
charts:
	$(DPB) charts --campaign "$(CAMPAIGN)"
