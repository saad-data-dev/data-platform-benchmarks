# Native Linux reproduction recipe

The published Quick campaigns used local native PostgreSQL and ClickHouse because the measurement host had no Docker daemon. This procedure recreates their software settings on Linux x86-64. Run from the repository root with the pinned Python environment. Ports 15432, 18123 and 19000 must be free. The native engines keep their files in a fresh temporary directory and bind to IPv4 loopback.

## Start the engines

The binary archives are the Zonky PostgreSQL 17.5 distribution and the official ClickHouse 25.3.3.42 release. Verify the archive hashes before executing them.

```bash
uv sync --locked
export DPB_NATIVE_DIR=$(mktemp -d /tmp/dpb-reference.XXXXXXXX)
mkdir -p "$DPB_NATIVE_DIR/pg" "$DPB_NATIVE_DIR/ch"
(
  cd "$DPB_NATIVE_DIR"
  curl -fsSLo postgres.jar https://repo.maven.apache.org/maven2/io/zonky/test/postgres/embedded-postgres-binaries-linux-amd64/17.5.0/embedded-postgres-binaries-linux-amd64-17.5.0.jar
  curl -fsSLo clickhouse.tgz https://packages.clickhouse.com/tgz/stable/clickhouse-common-static-25.3.3.42-amd64.tgz
  sha256sum -c <<'HASHES'
646f3269075d1a23904127374e3cdbcef96beb32979fedee25d835877400fcbe  postgres.jar
05be9e421608694e83b48b0eee6695dd65e1c90b3d4403521fdce2f65ec23292  clickhouse.tgz
HASHES
  unzip -p postgres.jar postgres-linux-x86_64.txz | tar -xJ -C pg
  tar -xzf clickhouse.tgz -C ch --strip-components=3 --wildcards '*/usr/bin/clickhouse'
)
export DPB_POSTGRES_PASSWORD=dpb_local_postgres
export DPB_CLICKHOUSE_PASSWORD=dpb_local_clickhouse
(
  umask 077
  cd "$DPB_NATIVE_DIR"
  printf '%s\n' "$DPB_POSTGRES_PASSWORD" > postgres-password
  pg/bin/initdb -D pgdata -U dpb --no-locale --auth=scram-sha-256 --pwfile=postgres-password
  pg/bin/pg_ctl -D pgdata -l "$PWD/postgres.log" \
    -o "-p 15432 -h 127.0.0.1 -k $PWD -c shared_buffers=256MB -c max_parallel_workers_per_gather=1 -c jit=off" -w start
  cat > clickhouse.xml <<XML
<clickhouse>
    <logger><level>warning</level><log>$PWD/clickhouse.log</log></logger>
    <path>$PWD/chdata/</path>
    <listen_host>127.0.0.1</listen_host>
    <http_port>18123</http_port>
    <tcp_port>19000</tcp_port>
    <max_server_memory_usage>4294967296</max_server_memory_usage>
    <max_thread_pool_size>256</max_thread_pool_size>
    <background_schedule_pool_size>16</background_schedule_pool_size>
    <profiles><default><max_threads>2</max_threads><log_queries>1</log_queries></default></profiles>
    <users><dpb><password>$DPB_CLICKHOUSE_PASSWORD</password><networks><ip>127.0.0.1</ip></networks><profile>default</profile><quota>default</quota><access_management>1</access_management></dpb></users>
    <quotas><default/></quotas>
    <query_log><database>system</database><table>query_log</table><flush_interval_milliseconds>1000</flush_interval_milliseconds></query_log>
</clickhouse>
XML
  ch/clickhouse server --config-file="$PWD/clickhouse.xml" --pid-file="$PWD/ch.pid" --daemon
  curl -fsS --retry 15 --retry-connrefused http://127.0.0.1:18123/ping
  ch/clickhouse client --host 127.0.0.1 --port 19000 --user dpb --password "$DPB_CLICKHOUSE_PASSWORD" -q 'CREATE DATABASE dpb'
)
uv run python - <<'PY'
import os
import psycopg

with psycopg.connect(host="127.0.0.1", port=15432, dbname="postgres", user="dpb",
                     password=os.environ["DPB_POSTGRES_PASSWORD"], autocommit=True) as conn:
    conn.execute("CREATE DATABASE dpb ENCODING 'UTF8' TEMPLATE template0")
PY
```

## Generate, load and measure both volumes

```bash
set -e
note=$(uv run python -c 'import json; print(json.load(open("docs/publications/evidence/100000/campaign.json"))["settings"]["runtime_note"])')
reports=()
for rows in 10000 100000; do
  data="datasets/ecommerce-v1-$rows-42"
  uv run dpb generate --rows "$rows" --seed 42
  uv run dpb load --data "$data"
  campaign=$(uv run dpb benchmark --data "$data" --runtime-note "$note")
  uv run dpb report --campaign "$campaign"
  reports+=(--campaign "$campaign")
done
uv run dpb report "${reports[@]}"
```

If an identical dataset already exists, use its published manifest and skip its generation command. To reproduce the concurrency smoke check, add `--scenarios count,complex --repetitions 2 --concurrency 2` to a Quick run against the 10,000-item dataset.

Compare dataset checksums and per-scenario result digests with the [curated evidence](../publications/README.md). Query latency, background merge state and relation size can vary. The native process settings differ from the Compose reference configuration.

## Stop the native services

```bash
"$DPB_NATIVE_DIR/pg/bin/pg_ctl" -D "$DPB_NATIVE_DIR/pgdata" -m fast -w stop
kill -TERM "$(cat "$DPB_NATIVE_DIR/ch.pid")"
```

The commands preserve the temporary engine files.
