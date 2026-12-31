import os
import re
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter
from typing import Any

import clickhouse_connect
from sqlalchemy import URL, create_engine
from sqlalchemy.pool import NullPool

from data_platform_benchmarks.core.model import DATES, PARENT_KEYS, TABLES, TEXT


class Database:
    def __init__(self, engine: str, timeout: int, threads: int):
        self.engine = engine
        self.timeout = timeout
        self.threads = threads
        self.pool = None
        if engine == "postgres":
            self.pool = create_engine(
                URL.create(
                    "postgresql+psycopg",
                    "dpb",
                    os.getenv("DPB_POSTGRES_PASSWORD", "dpb_local_postgres"),
                    "127.0.0.1",
                    int(os.getenv("DPB_POSTGRES_PORT", "15432")),
                    "dpb",
                ),
                poolclass=NullPool,
                hide_parameters=True,
                connect_args={
                    "connect_timeout": min(timeout, 10),
                    "options": f"-c statement_timeout={timeout * 1000} -c timezone=UTC",
                },
            )

    @contextmanager
    def session(self):
        if self.pool is not None:
            connection = self.pool.raw_connection()
            try:
                yield connection
            finally:
                connection.close()
        else:
            client = clickhouse_connect.get_client(
                host="127.0.0.1",
                port=int(os.getenv("DPB_CLICKHOUSE_PORT", "18123")),
                username="dpb",
                password=os.getenv("DPB_CLICKHOUSE_PASSWORD", "dpb_local_clickhouse"),
                database="dpb",
                connect_timeout=min(self.timeout, 10),
                send_receive_timeout=self.timeout + 5,
                query_retries=0,
                autogenerate_session_id=False,
            )
            try:
                yield client
            finally:
                client.close()

    def query(self, session: Any, sql: str) -> tuple[list, str | None]:
        if self.engine == "postgres":
            with session.cursor() as cursor:
                cursor.execute(sql)
                return cursor.fetchall(), None
        result = session.query(
            sql,
            settings={
                "max_threads": self.threads,
                "max_execution_time": self.timeout,
                "use_query_cache": 0,
                "log_queries": 1,
                "wait_end_of_query": 1,
            },
        )
        return result.result_rows, result.query_id

    def create_table(self, namespace: str, table: str, layout: str) -> str:
        columns = TABLES[table]
        pg = self.engine == "postgres"
        defs = []
        for name in columns:
            dtype = (
                ("TEXT" if pg else "String")
                if name in TEXT
                else ("DATE" if pg else "Date")
                if name in DATES
                else ("BIGINT" if pg else "Int64")
            )
            defs.append(f"{name} {dtype}" + (" NOT NULL" if pg else ""))
        order = columns[0]
        if pg:
            defs.append(f"PRIMARY KEY ({order})")
            for column, parent in PARENT_KEYS.get(table, {}).items():
                defs.append(f"FOREIGN KEY ({column}) REFERENCES {namespace}.{parent}")
        statement = f"CREATE TABLE {namespace}.{table} ({', '.join(defs)})"
        if pg:
            return statement
        if layout == "tuned" and table == "orders":
            return (
                statement
                + " ENGINE=MergeTree PARTITION BY toYYYYMM(order_day) ORDER BY (order_day, order_id)"
            )
        if layout == "tuned" and table == "order_items":
            order = "(product_id, order_id, item_id)"
        return statement + f" ENGINE=MergeTree ORDER BY {order}"

    def load(
        self, namespace: str, directory: Path, manifest: dict, layout: str
    ) -> dict:
        elapsed = {}
        postgres = self.engine == "postgres"
        with self.session() as session:
            command = session.cursor().execute if postgres else session.command
            command(f"CREATE {'SCHEMA' if postgres else 'DATABASE'} {namespace}")
            for table in TABLES:
                command(self.create_table(namespace, table, layout))
                start = perf_counter()
                with (directory / f"{table}.csv").open("rb") as handle:
                    if postgres:
                        with session.cursor().copy(
                            f"COPY {namespace}.{table} FROM STDIN WITH (FORMAT csv)"
                        ) as copy:
                            while chunk := handle.read(1024 * 1024):
                                copy.write(chunk)
                        session.commit()
                    else:
                        session.raw_insert(
                            f"{namespace}.{table}",
                            insert_block=(
                                chunk
                                for chunk in iter(lambda: handle.read(1024 * 1024), b"")
                            ),
                            fmt="CSV",
                            settings={"max_execution_time": self.timeout},
                        )
                elapsed[table] = perf_counter() - start
            if postgres:
                if layout == "tuned":
                    for table, column in (
                        ("orders", "order_day"),
                        ("orders", "customer_id"),
                        ("order_items", "order_id"),
                        ("order_items", "product_id"),
                    ):
                        command(f"CREATE INDEX ON {namespace}.{table} ({column})")
                for table in TABLES:
                    command(f"ANALYZE {namespace}.{table}")
                session.commit()
            for table in TABLES:
                actual = self.query(
                    session, f"SELECT count(*) FROM {namespace}.{table}"
                )[0][0][0]
                if actual != manifest["tables"][table]["rows"]:
                    raise ValueError(
                        f"{self.engine}.{table}: loaded {actual} unexpected rows"
                    )
        return elapsed

    def metadata(self, namespace: str) -> dict:
        if not re.fullmatch(r"dpb_[a-f0-9]{12}", namespace):
            raise ValueError("Invalid benchmark namespace")
        with self.session() as session:
            version = self.query(session, "SELECT version()")[0][0][0]
            if self.engine == "postgres":
                storage = {
                    table: self.query(
                        session, f"SELECT pg_total_relation_size('{namespace}.{table}')"
                    )[0][0][0]
                    for table in TABLES
                }
                configuration = {
                    key: self.query(session, f"SHOW {key}")[0][0][0]
                    for key in (
                        "shared_buffers",
                        "work_mem",
                        "max_parallel_workers_per_gather",
                        "jit",
                    )
                }
                uncompressed_bytes = compressed_bytes = None
            else:
                parts = self.query(
                    session,
                    f"""
                    SELECT table, sum(bytes_on_disk), sum(data_uncompressed_bytes), sum(data_compressed_bytes)
                    FROM system.parts WHERE active AND database = '{namespace}' GROUP BY table
                """,
                )[0]
                storage = {name: disk for name, disk, _, _ in parts}
                uncompressed_bytes = sum(raw for _, _, raw, _ in parts)
                compressed_bytes = sum(compressed for _, _, _, compressed in parts)
                configuration = {"max_threads": self.threads, "use_query_cache": 0}
        return {
            "version": version,
            "table_storage_bytes": storage,
            "storage_bytes": sum(storage.values()),
            "uncompressed_payload_bytes": uncompressed_bytes,
            "compressed_payload_bytes": compressed_bytes,
            "payload_compression_ratio": uncompressed_bytes / compressed_bytes
            if compressed_bytes
            else None,
            "settings": configuration,
        }

    def telemetry(self, ids: list[str]) -> dict:
        if not ids or self.engine != "clickhouse":
            return {}
        safe = [item for item in ids if re.fullmatch(r"[a-fA-F0-9-]{36}", item)]
        if not safe:
            return {}
        with self.session() as session:
            session.command("SYSTEM FLUSH LOGS")
            values = ",".join(f"'{item}'" for item in safe)
            rows = self.query(
                session,
                f"""
                SELECT query_id, query_duration_ms, memory_usage,
                       if(mapContains(ProfileEvents, 'UserTimeMicroseconds') OR
                          mapContains(ProfileEvents, 'SystemTimeMicroseconds'),
                          ProfileEvents['UserTimeMicroseconds'] + ProfileEvents['SystemTimeMicroseconds'],
                          NULL),
                       read_bytes
                FROM system.query_log WHERE type = 'QueryFinish' AND query_id IN ({values})
            """,
            )[0]
        return {
            qid: {
                "server_ms": duration,
                "server_peak_memory_bytes": memory,
                "server_cpu_ms": cpu / 1000 if cpu is not None else None,
                "server_read_bytes": read,
            }
            for qid, duration, memory, cpu, read in rows
        }
