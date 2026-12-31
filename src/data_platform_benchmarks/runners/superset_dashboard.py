import json
import logging
import os
import random
import shutil
import subprocess
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from time import monotonic, perf_counter, sleep
from urllib.error import URLError
from urllib.request import urlopen
from uuid import uuid4

import polars as pl
from redis import Redis

from data_platform_benchmarks.connectors.database import Database
from data_platform_benchmarks.core.environment import host, resources
from data_platform_benchmarks.core.model import read_json, sha256, write_json
from data_platform_benchmarks.runners.campaign import (
    dataset_manifest,
    digest,
    fingerprint,
    timestamp,
)

LOG = logging.getLogger(__name__)
DESCRIPTION = {"ecommerce-dashboard": "Open the three-chart e-commerce dashboard"}
TTL = 300
MODES = {"cache-disabled": -1, "warm-cache": TTL}
VIEWS = {
    "by_month": (
        "to_char(o.order_day, 'YYYY-MM')",
        "JOIN {schema}.orders o USING (order_id)",
    ),
    "by_channel": ("o.channel", "JOIN {schema}.orders o USING (order_id)"),
    "by_category": ("p.category", "JOIN {schema}.products p USING (product_id)"),
}
ASSETS = Path("infrastructure/superset")
TABLES_READY = """() => Array.from(document.querySelectorAll('table'))
    .filter(table => table.getClientRects().length && table.querySelector('tbody tr')).length >= 3"""


def chart_digest(rows: list[dict]) -> str:
    values = []
    for row in rows:
        label, items, revenue = (
            row[key] for key in ("label", "items", "revenue_cents")
        )
        if (
            not isinstance(label, str)
            or type(items) not in (int, float)
            or type(revenue) not in (int, float)
        ):
            raise ValueError("Unexpected dashboard data types")
        if items != int(items) or revenue != int(revenue):
            raise ValueError("Expected exact integer dashboard counts and revenue")
        values.append((label, int(items), int(revenue)))
    return digest(sorted(values))


def check_cache_keys(ttls: list[int], expected: int) -> None:
    if len(ttls) != expected or any(not 0 < ttl <= TTL for ttl in ttls):
        raise ValueError(
            f"Expected {expected} expiring chart cache keys, found TTLs {sorted(ttls)}"
        )


@contextmanager
def app_runtime(
    runtime: Path, root: Path, namespace: str, cid: str, port: int, timeout: int
):
    env = os.environ | {
        "DPB_SUPERSET_SECRET": token_urlsafe(48),
        "DPB_SUPERSET_PASSWORD": token_urlsafe(24),
        "DPB_SUPERSET_RUN": cid,
        "SUPERSET_CONFIG_PATH": str((ASSETS / "superset_config.py").resolve()),
        "FLASK_APP": "superset.app:create_app",
        "PYTHONPATH": str(ASSETS.resolve()),
        "SUPERSET_LOG_LEVEL": "WARNING",
    }
    with TemporaryDirectory(prefix="instance-", dir=root) as home:
        env["DPB_SUPERSET_HOME"] = str(Path(home).resolve())
        provision = Path(home) / "dashboard.json"
        with (root / "superset.log").open("w") as logs:
            for command in (
                [str(runtime / "superset"), "db", "upgrade"],
                [str(runtime / "superset"), "init"],
                [
                    str(runtime / "python"),
                    str(ASSETS / "provision.py"),
                    namespace,
                    str(provision),
                ],
            ):
                subprocess.run(
                    command,
                    env=env,
                    stdout=logs,
                    stderr=subprocess.STDOUT,
                    check=True,
                    timeout=180,
                )
            process = subprocess.Popen(
                [
                    str(runtime / "gunicorn"),
                    "--workers",
                    "1",
                    "--threads",
                    "6",
                    "--timeout",
                    str(timeout),
                    "--bind",
                    f"127.0.0.1:{port}",
                    "superset.app:create_app()",
                ],
                env=env,
                stdout=logs,
                stderr=subprocess.STDOUT,
            )
            try:
                base = f"http://127.0.0.1:{port}"
                deadline = monotonic() + timeout
                while monotonic() < deadline and process.poll() is None:
                    try:
                        with urlopen(f"{base}/health", timeout=1) as reply:
                            if reply.status == 200:
                                break
                    except (OSError, URLError):
                        sleep(0.25)
                else:
                    raise RuntimeError(
                        f"Superset failed to become healthy. See {root / 'superset.log'}"
                    )
                yield base, env["DPB_SUPERSET_PASSWORD"], read_json(provision)
            finally:
                process.terminate()
                try:
                    process.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def visit(
    browser,
    storage: dict,
    url: str,
    timeout: int,
    mode: str,
    charts: dict,
    expected: dict,
) -> dict:
    with browser.new_context(
        storage_state=storage, viewport={"width": 1440, "height": 1080}
    ) as context:
        page = context.new_page()
        completed = []

        def override(route):
            request = route.request
            if request.method != "POST":
                route.continue_()
                return
            payload = request.post_data_json
            payload["custom_cache_timeout"] = MODES[mode]
            payload["force"] = False
            route.continue_(post_data=json.dumps(payload))

        def track(request):
            if request.method == "POST" and "/api/v1/chart/data" in request.url:
                completed.append(request)

        page.route("**/api/v1/chart/data*", override)
        page.on("requestfinished", track)
        started = perf_counter()
        page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        page.wait_for_function(TABLES_READY, timeout=timeout)
        elapsed = (perf_counter() - started) * 1000
        observed = {}
        for request in completed:
            response = request.response()
            if response is None or not response.ok:
                raise ValueError("Failed Superset chart data response")
            dataset = str(request.post_data_json["datasource"]["id"])
            name = charts[dataset]
            result = response.json()["result"]
            if len(result) != 1:
                raise ValueError(f"Expected one query result for {name}")
            payload = result[0]
            fingerprint_value = chart_digest(payload["data"])
            if fingerprint_value != expected[name]:
                raise ValueError(f"Superset chart result mismatch for {name}")
            observed[name] = {
                "digest": fingerprint_value,
                "rows": len(payload["data"]),
                "is_cached": payload.get("is_cached") is True,
                "api_ms": request.timing["responseEnd"]
                - request.timing["requestStart"],
            }
        if set(observed) != set(expected) or len(completed) != len(expected):
            raise ValueError("Expected exactly three successful chart data requests")
        hits = sum(chart["is_cached"] for chart in observed.values())
        return {
            "dashboard_ms": elapsed,
            "chart_hits": hits,
            "chart_requests": len(observed),
            "charts": observed,
        }


def superset_campaign(directory: Path, settings: dict) -> str:
    from playwright.sync_api import sync_playwright

    runtime = (
        Path(os.getenv("DPB_SUPERSET_RUNTIME", ".superset-venv")).resolve() / "bin"
    )
    if not (runtime / "superset").is_file():
        raise ValueError("Install the isolated runtime with make superset-sync")
    manifest = dataset_manifest(directory)
    cid = uuid4().hex
    root = Path("results/raw") / cid
    root.mkdir(parents=True, exist_ok=False)
    namespace = f"dpb_{cid[:12]}"
    db = Database("postgres", settings["timeout"], 1)
    started_at = timestamp()
    db.load(namespace, directory, manifest, "reference")
    postgres = db.metadata(namespace)
    expected = {}
    with db.session() as connection:
        session = connection.driver_connection
        with session.cursor() as cursor:
            for name, (label, join) in VIEWS.items():
                query = f"""SELECT {label} AS label, count(*) AS items, sum(i.revenue_cents)::bigint AS revenue_cents
                    FROM {namespace}.order_items i {join.format(schema=namespace)}
                    GROUP BY {label}"""
                cursor.execute(f"CREATE VIEW {namespace}.{name} AS {query}")
                cursor.execute(query)
                expected[name] = digest(sorted(cursor.fetchall()))
        session.commit()
    cache = Redis(
        host="127.0.0.1",
        port=int(os.getenv("DPB_REDIS_PORT", "16379")),
        password=os.getenv("DPB_REDIS_PASSWORD", "dpb_local_redis"),
        socket_timeout=5,
    )

    def cache_ttls() -> list[int]:
        return [cache.ttl(key) for key in cache.scan_iter(f"dpb:superset:{cid}:*")]

    port = int(os.getenv("DPB_SUPERSET_PORT", "18088"))
    executable = (
        os.getenv("DPB_CHROME")
        or shutil.which("google-chrome")
        or shutil.which("chromium")
    )
    runtime_version = subprocess.check_output(
        [
            str(runtime / "python"),
            "-c",
            "from importlib.metadata import version; print(version('apache-superset'))",
        ],
        text=True,
    ).strip()
    with app_runtime(runtime, root, namespace, cid, port, settings["timeout"]) as (
        base,
        password,
        dashboard,
    ):
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                executable_path=executable, headless=True
            )
            try:
                url = f"{base}/superset/dashboard/{dashboard['dashboard_id']}/"
                with browser.new_context() as auth:
                    login = auth.new_page()
                    login.goto(f"{base}/login/")
                    login.locator('input[name="username"]').fill("dpb")
                    login.locator('input[name="password"]').fill(password)
                    login.locator('[type="submit"]').click()
                    login.wait_for_url(lambda value: "/login" not in value)
                    storage = auth.storage_state()
                outstanding = {
                    "id": cid,
                    "started_at": started_at,
                    "manifest": manifest,
                    "dataset": str(directory),
                    "hardware": host(),
                    "settings": settings,
                    "source": fingerprint(),
                    "superset_source": {
                        str(file): sha256(file)
                        for file in sorted(ASSETS.iterdir())
                        if file.is_file()
                    },
                    "postgres": {
                        "version": postgres["version"],
                        "allocation": resources("postgres"),
                        "schema": namespace,
                    },
                    "superset_version": runtime_version,
                    "redis_allocation": resources("redis"),
                    "redis_version": cache.info("server")["redis_version"],
                    "chart_cache": {
                        "disabled_reads": False,
                        "disabled_writes": False,
                        "warm_ttl_seconds": TTL,
                    },
                    "browser_version": browser.version,
                    "playwright_version": version("playwright"),
                    "expected": expected,
                }
                write_json(root / "campaign.json", outstanding)
                timeout = settings["timeout"] * 1000

                def load(mode: str) -> dict:
                    return visit(
                        browser,
                        storage,
                        url,
                        timeout,
                        mode,
                        dashboard["datasets"],
                        expected,
                    )

                for mode in MODES:
                    for _ in range(settings["warmups"]):
                        load(mode)
                    validated = load(mode)
                    required = 3 if mode == "warm-cache" else 0
                    if validated["chart_hits"] != required:
                        raise ValueError(
                            f"Cache policy preflight failed for {mode}: got {validated['chart_hits']} hits"
                        )
                    check_cache_keys(cache_ttls(), required)
                modes = list(MODES)
                if settings["order"] == "random":
                    random.Random(settings["order_seed"]).shuffle(modes)
                for trial in range(settings["repetitions"]):
                    order = (
                        modes[::-1]
                        if settings["order"] == "random" and trial % 2
                        else modes
                    )
                    for stage, mode in enumerate(order):
                        try:
                            result = load(mode)
                            expected_hits = 3 if mode == "warm-cache" else 0
                            result["status"] = (
                                "ok"
                                if result["chart_hits"] == expected_hits
                                else "cache_mismatch"
                            )
                        except Exception as error:
                            result = {
                                "status": "error",
                                "error_type": type(error).__name__,
                            }
                            LOG.warning(
                                "superset_visit_failed mode=%s error=%s", mode, error
                            )
                        write_json(
                            root / "batches" / f"{trial:03}-{stage}.json",
                            {
                                "campaign_id": cid,
                                "trial": trial,
                                "stage": stage,
                                "mode": mode,
                                "recorded_at": timestamp(),
                                **result,
                            },
                        )
                check_cache_keys(cache_ttls(), len(expected))
            finally:
                browser.close()
    records = [read_json(path) for path in sorted((root / "batches").glob("*.json"))]
    write_json(root / "samples.json", records)
    flat = [
        {key: value for key, value in row.items() if key != "charts"} for row in records
    ]
    pl.from_dicts(flat, infer_schema_length=None).write_csv(root / "samples.csv")
    outstanding.update(
        finished_at=timestamp(),
        failed_samples=sum(row["status"] != "ok" for row in records),
    )
    write_json(root / "campaign.json", outstanding)
    LOG.info("superset_campaign_complete campaign=%s page_loads=%s", cid, len(records))
    return cid
