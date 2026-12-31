import argparse
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from dotenv import load_dotenv

from data_platform_benchmarks.core.environment import capacity, docker, host
from data_platform_benchmarks.core.model import ENGINES, read_json
from data_platform_benchmarks.generators.ecommerce import generate
from data_platform_benchmarks.runners.campaign import load_dataset, run
from data_platform_benchmarks.runners.file_formats import (
    FORMATS,
    REGISTRY,
    file_campaign,
)
from data_platform_benchmarks.runners.indexing import DESCRIPTION as INDEX_SCENARIOS
from data_platform_benchmarks.runners.indexing import indexing_campaign
from data_platform_benchmarks.runners.loading import DESCRIPTION as LOADING_SCENARIOS
from data_platform_benchmarks.runners.loading import loading_campaign
from data_platform_benchmarks.runners.partitioning import (
    DESCRIPTION as PARTITION_SCENARIOS,
)
from data_platform_benchmarks.runners.partitioning import partition_campaign
from data_platform_benchmarks.runners.pipeline_scenarios import TRANSFORMATIONS
from data_platform_benchmarks.runners.pipelines import pipeline_campaign
from data_platform_benchmarks.runners.redis_cache import DESCRIPTION, redis_campaign
from data_platform_benchmarks.runners.scenarios import SCENARIOS
from data_platform_benchmarks.runners.superset_dashboard import (
    DESCRIPTION as SUPERSET_SCENARIOS,
)
from data_platform_benchmarks.runners.superset_dashboard import superset_campaign

SUITES = (
    "postgres-vs-clickhouse",
    "csv-vs-parquet",
    "pandas-vs-polars-vs-sql",
    "redis-caching",
    "full-vs-incremental",
    "partitioning",
    "indexing",
    "superset-performance",
)


class JsonLog(logging.Formatter):
    def format(self, record):
        return json.dumps({"level": record.levelname, "message": record.getMessage()})


def selection(value: str, choices) -> list[str]:
    names = value.split(",")
    if len(set(names)) != len(names) or set(names).difference(choices):
        raise ValueError(f"Expected unique values from {', '.join(choices)}")
    return names


def identifier(value: str) -> str:
    if not re.fullmatch(r"[a-f0-9]{32}", value):
        raise ValueError("Expected a 32-character campaign ID")
    return value


def positive(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("Expected a positive integer")
    return number


def dataset_options(parser):
    parser.add_argument(
        "--data", type=Path, required=True, help="Generated dataset directory"
    )
    parser.add_argument("--layout", choices=("reference", "tuned"), default="reference")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="dpb", description="Reproducible data platform benchmarks"
    )
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor")
    infra = commands.add_parser("infrastructure")
    infra.add_argument("action", choices=("start", "status", "stop"))
    infra.add_argument("--cpus", type=float)
    infra.add_argument("--memory")
    gen = commands.add_parser("generate")
    gen.add_argument("--dataset", choices=("ecommerce",), default="ecommerce")
    gen.add_argument("--rows", type=positive, default=10_000)
    gen.add_argument("--seed", type=int, default=42)
    gen.add_argument("--allow-large", action="store_true")
    load = commands.add_parser("load")
    dataset_options(load)
    load.add_argument("--engines", default=",".join(ENGINES))
    load.add_argument("--timeout", type=positive, default=600)
    load.add_argument("--threads", type=positive, default=2)
    load.add_argument("--allow-large", action="store_true")
    bench = commands.add_parser("benchmark")
    dataset_options(bench)
    bench.add_argument(
        "--suite",
        choices=SUITES,
        default="postgres-vs-clickhouse",
    )
    bench.add_argument(
        "--profile", choices=("quick", "standard", "stress"), default="quick"
    )
    bench.add_argument("--engines")
    bench.add_argument(
        "--requests", type=positive, help="Requests per mode per Redis trial"
    )
    bench.add_argument("--ttl", type=positive, help="Redis entry lifetime in seconds")
    bench.add_argument("--scenarios")
    bench.add_argument("--formats", help="Comma-separated CSV/Parquet variants")
    bench.add_argument(
        "--row-group-size", type=positive, help="Rows per Parquet row group"
    )
    bench.add_argument("--cache", choices=("warm", "restart"), default="warm")
    bench.add_argument("--order", choices=("fixed", "random"), default="random")
    bench.add_argument("--order-seed", type=int, default=42)
    bench.add_argument("--warmups", type=int)
    bench.add_argument("--threads", type=positive)
    for key in ("repetitions", "concurrency", "timeout"):
        bench.add_argument(f"--{key}", type=positive)
    bench.add_argument(
        "--container-sample-seconds",
        type=positive,
        help="Optional Docker CPU and memory sample interval",
    )
    bench.add_argument(
        "--runtime-note",
        help="Record non-Compose settings or other experimental context",
    )
    bench.add_argument("--allow-large", action="store_true")
    bench.add_argument("--allow-stress", action="store_true")
    resume = commands.add_parser("resume")
    resume.add_argument("campaign")
    resume.add_argument("--allow-stress", action="store_true")
    resume.add_argument("--allow-large", action="store_true")
    commands.add_parser("campaigns")
    scenarios = commands.add_parser("scenarios")
    scenarios.add_argument(
        "--suite",
        choices=SUITES,
        default="postgres-vs-clickhouse",
    )
    for name in ("report", "charts"):
        output = commands.add_parser(name)
        output.add_argument("--campaign", action="append", required=True)
        if name == "report":
            output.add_argument(
                "--format", choices=("markdown", "html", "all"), default="all"
            )
    return cli


def check_run(load, settings, args):
    rows = load["manifest"]["order_items"]
    if settings["profile"] == "stress":
        if not args.allow_stress:
            raise ValueError("Stress execution requires --allow-stress")
        capacity(max(rows, 10_000_000), args.allow_large or args.allow_stress)
    else:
        capacity(rows, args.allow_large)


def run_file_benchmark(args, profile: dict) -> str:
    if args.profile == "stress":
        raise ValueError("CSV vs Parquet supports Quick and Standard")
    if (
        args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.concurrency not in (None, 1)
        or args.threads is not None
        or args.timeout is not None
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "CSV vs Parquet uses warm file scans with one worker and no server options"
        )
    manifest = read_json(args.data / "manifest.json")
    rows = manifest["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"{args.profile} requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    capacity(rows, args.allow_large)
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    if warmups < 1:
        raise ValueError("Warm file scans require at least one warm-up")
    formats = selection(args.formats or ",".join(FORMATS), FORMATS)
    if "csv" not in formats or len(formats) < 2:
        raise ValueError("Choose CSV and at least one Parquet variant")
    row_group_size = args.row_group_size or 16_384
    if row_group_size > 1_048_576:
        raise ValueError("Parquet row groups are limited to 1,048,576 rows")
    settings = {
        "suite": args.suite,
        "profile": args.profile,
        "cache": "warm",
        "order": args.order,
        "order_seed": args.order_seed,
        "warmups": warmups,
        "repetitions": args.repetitions or 20,
        "formats": formats,
        "row_group_size": row_group_size,
        "scenarios": selection(args.scenarios or ",".join(REGISTRY), REGISTRY),
        "runtime_note": args.runtime_note,
    }
    return file_campaign(args.data, settings)


def run_pipeline_benchmark(args, profile: dict) -> str:
    if args.profile != "quick":
        raise ValueError("Pandas vs Polars vs SQL currently supports Quick")
    if (
        args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.formats
        or args.row_group_size
        or args.concurrency not in (None, 1)
        or args.threads is not None
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "Use the three built-in approaches in the warm Quick configuration"
        )
    rows = read_json(args.data / "manifest.json")["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"quick requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    if warmups < 1:
        raise ValueError("Warm transformations require at least one warm-up")
    return pipeline_campaign(
        args.data,
        {
            "suite": args.suite,
            "profile": args.profile,
            "cache": "warm",
            "order": args.order,
            "order_seed": args.order_seed,
            "warmups": warmups,
            "repetitions": args.repetitions or 20,
            "timeout": args.timeout or profile["timeout"],
            "scenarios": selection(
                args.scenarios or ",".join(TRANSFORMATIONS), TRANSFORMATIONS
            ),
            "runtime_note": args.runtime_note,
        },
    )


def run_cache_benchmark(args, profile: dict) -> str:
    if args.profile != "quick":
        raise ValueError("Redis caching currently supports Quick")
    if (
        args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.formats
        or args.row_group_size
        or args.concurrency not in (None, 1)
        or args.threads is not None
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "Redis Quick compares both modes using warm PostgreSQL and a fresh cache namespace"
        )
    rows = read_json(args.data / "manifest.json")["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"quick requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    repetitions, requests, ttl = (
        args.repetitions or 4,
        args.requests or 200,
        args.ttl or 300,
    )
    if (
        not 1 <= warmups <= 10
        or repetitions > 20
        or not 10 <= requests <= 1000
        or ttl > 3600
    ):
        raise ValueError(
            "Use 1–10 warm-ups, at most 20 trials, 10–1000 requests, and a TTL up to 3600 seconds"
        )
    return redis_campaign(
        args.data,
        {
            "suite": args.suite,
            "profile": args.profile,
            "cache": "fresh-namespace",
            "warmups": warmups,
            "repetitions": repetitions,
            "requests": requests,
            "ttl": ttl,
            "order": args.order,
            "order_seed": args.order_seed,
            "timeout": args.timeout or profile["timeout"],
            "scenarios": selection(
                args.scenarios or ",".join(DESCRIPTION), DESCRIPTION
            ),
            "runtime_note": args.runtime_note,
        },
    )


def run_loading_benchmark(args, profile: dict) -> str:
    if (
        args.profile != "quick"
        or args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.formats
        or args.row_group_size
        or args.concurrency not in (None, 1)
        or args.threads is not None
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "Full vs Incremental uses a single PostgreSQL client and the warm Quick profile"
        )
    rows = read_json(args.data / "manifest.json")["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"quick requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    repetitions = args.repetitions or 8
    if not 1 <= warmups <= 5 or repetitions > 20:
        raise ValueError("Use 1–5 warm-ups and at most 20 repetitions")
    return loading_campaign(
        args.data,
        {
            "suite": args.suite,
            "profile": args.profile,
            "order": args.order,
            "order_seed": args.order_seed,
            "repetitions": repetitions,
            "warmups": warmups,
            "timeout": args.timeout or profile["timeout"],
            "scenarios": selection(
                args.scenarios or ",".join(LOADING_SCENARIOS), LOADING_SCENARIOS
            ),
            "runtime_note": args.runtime_note,
        },
    )


def run_partition_benchmark(args, profile: dict) -> str:
    if (
        args.profile != "quick"
        or args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.formats
        or args.row_group_size
        or args.concurrency not in (None, 1)
        or args.threads is not None
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "Partitioning uses a single PostgreSQL client and the warm Quick profile"
        )
    rows = read_json(args.data / "manifest.json")["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"quick requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    repetitions = args.repetitions or 12
    if not 1 <= warmups <= 5 or repetitions > 30:
        raise ValueError("Use 1–5 warm-ups and at most 30 repetitions")
    return partition_campaign(
        args.data,
        {
            "suite": args.suite,
            "profile": args.profile,
            "order": args.order,
            "order_seed": args.order_seed,
            "repetitions": repetitions,
            "warmups": warmups,
            "timeout": args.timeout or profile["timeout"],
            "scenarios": selection(
                args.scenarios or ",".join(PARTITION_SCENARIOS), PARTITION_SCENARIOS
            ),
            "runtime_note": args.runtime_note,
        },
    )


def run_indexing_benchmark(args, profile: dict) -> str:
    if (
        args.profile != "quick"
        or args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.formats
        or args.row_group_size
        or args.concurrency not in (None, 1)
        or args.threads is not None
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "Indexing uses a single PostgreSQL client and the warm Quick profile"
        )
    rows = read_json(args.data / "manifest.json")["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"quick requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    repetitions = args.repetitions or 6
    if not 1 <= warmups <= 5 or repetitions > 30:
        raise ValueError("Use 1–5 warm-ups and at most 30 repetitions")
    return indexing_campaign(
        args.data,
        {
            "suite": args.suite,
            "profile": args.profile,
            "order": args.order,
            "order_seed": args.order_seed,
            "repetitions": repetitions,
            "warmups": warmups,
            "timeout": args.timeout or profile["timeout"],
            "scenarios": selection(
                args.scenarios or ",".join(INDEX_SCENARIOS), INDEX_SCENARIOS
            ),
            "runtime_note": args.runtime_note,
        },
    )


def run_superset_benchmark(args, profile: dict) -> str:
    if (
        args.profile != "quick"
        or args.engines
        or args.layout != "reference"
        or args.cache != "warm"
        or args.formats
        or args.row_group_size
        or args.threads is not None
        or args.concurrency not in (None, 1)
        or args.container_sample_seconds is not None
    ):
        raise ValueError(
            "Superset uses Quick with a single browser and both chart cache settings"
        )
    rows = read_json(args.data / "manifest.json")["order_items"]
    if not profile["min_rows"] <= rows <= profile["max_rows"]:
        raise ValueError(
            f"quick requires {profile['min_rows']} to {profile['max_rows']} order items"
        )
    warmups = profile["warmups"] if args.warmups is None else args.warmups
    repetitions = args.repetitions or 6
    if not 1 <= warmups <= 5 or repetitions > 20:
        raise ValueError("Use 1–5 warm-ups and at most 20 repetitions")
    return superset_campaign(
        args.data,
        {
            "suite": args.suite,
            "profile": args.profile,
            "order": args.order,
            "order_seed": args.order_seed,
            "repetitions": repetitions,
            "warmups": warmups,
            "timeout": args.timeout or profile["timeout"],
            "scenarios": selection(
                args.scenarios or ",".join(SUPERSET_SCENARIOS), SUPERSET_SCENARIOS
            ),
            "runtime_note": args.runtime_note,
        },
    )


def execute(args) -> int:
    match args.command:
        case "doctor":
            data = host()
            for name in ("docker", "git", "uv"):
                binary = shutil.which(name)
                if name == "uv" and not binary:
                    candidate = Path.home() / ".local/bin/uv"
                    binary = str(candidate) if candidate.is_file() else None
                data[name] = None
                if binary:
                    result = subprocess.run(
                        [binary, "--version"],
                        capture_output=True,
                        text=True,
                        timeout=15,
                    )
                    data[name] = result.stdout.strip() or None
            print(json.dumps(data, indent=2))
        case "infrastructure":
            if args.cpus is not None:
                if not 0 < args.cpus <= len(os.sched_getaffinity(0)):
                    raise ValueError(
                        "CPU allocation must be positive and fit the host CPU affinity"
                    )
                os.environ["DPB_CPUS"] = str(args.cpus)
            if args.memory:
                if not re.fullmatch(r"[1-9][0-9]*[mg]", args.memory):
                    raise ValueError("Use a memory limit such as 2g or 1536m")
                os.environ["DPB_MEMORY"] = args.memory
            flags = {
                "start": ("up", "-d", "--wait", "--wait-timeout", "150"),
                "status": ("ps",),
                "stop": ("stop",),
            }
            docker("compose", *flags[args.action])
        case "generate":
            capacity(args.rows, args.allow_large)
            print(generate(Path("datasets"), args.rows, args.seed))
        case "load":
            manifest = read_json(args.data / "manifest.json")
            capacity(manifest["order_items"], args.allow_large, args.data)
            load_dataset(
                args.data,
                selection(args.engines, ENGINES),
                args.layout,
                args.timeout,
                args.threads,
            )
            print(args.data / f"load-{args.layout}.json")
        case "benchmark":
            with Path("configs/profiles.toml").open("rb") as handle:
                profile = tomllib.load(handle)[args.profile]
            if args.suite != "redis-caching" and (args.requests or args.ttl):
                raise ValueError("--requests and --ttl are specific to Redis caching")
            runner = {
                "csv-vs-parquet": run_file_benchmark,
                "pandas-vs-polars-vs-sql": run_pipeline_benchmark,
                "redis-caching": run_cache_benchmark,
                "full-vs-incremental": run_loading_benchmark,
                "partitioning": run_partition_benchmark,
                "indexing": run_indexing_benchmark,
                "superset-performance": run_superset_benchmark,
            }.get(args.suite)
            if runner is not None:
                cid = runner(args, profile)
                print(cid)
                return int(
                    read_json(Path("results/raw") / cid / "campaign.json")[
                        "failed_samples"
                    ]
                    > 0
                )
            if args.formats or args.row_group_size:
                raise ValueError(
                    "--formats and --row-group-size are specific to CSV vs Parquet"
                )
            args.threads = args.threads or 2
            load = read_json(args.data / f"load-{args.layout}.json")
            rows = load["manifest"]["order_items"]
            if not profile["min_rows"] <= rows <= profile["max_rows"]:
                raise ValueError(
                    f"{args.profile} requires {profile['min_rows']} to {profile['max_rows']} order items"
                )
            engines = (
                selection(args.engines, ENGINES)
                if args.engines
                else list(load["engines"])
            )
            if set(engines).difference(load["engines"]):
                raise ValueError("Selected engine has no completed load")
            settings = {
                key: value
                for key, value in vars(args).items()
                if key
                in (
                    "suite",
                    "profile",
                    "layout",
                    "cache",
                    "order",
                    "order_seed",
                    "threads",
                    "container_sample_seconds",
                    "runtime_note",
                )
            }
            settings.update(
                engines=engines,
                scenarios=selection(args.scenarios or ",".join(SCENARIOS), SCENARIOS),
            )
            for key in ("warmups", "repetitions", "concurrency", "timeout"):
                settings[key] = (
                    profile[key] if getattr(args, key) is None else getattr(args, key)
                )
            if settings["warmups"] < 0 or (
                args.cache == "warm" and settings["warmups"] == 0
            ):
                raise ValueError("Warm cache requires at least one warm-up")
            if args.cache == "restart":
                settings["warmups"] = 0
                if settings["concurrency"] != 1:
                    raise ValueError("Restart mode requires concurrency 1")
            check_run(load, settings, args)
            campaign_id = run(load, settings)
            print(campaign_id)
            return int(
                read_json(Path("results/raw") / campaign_id / "campaign.json")[
                    "failed_samples"
                ]
                > 0
            )
        case "resume":
            campaign_id = identifier(args.campaign)
            state = read_json(Path("results/raw") / campaign_id / "campaign.json")
            suite = state["settings"]["suite"]
            if suite == "superset-performance":
                raise ValueError(
                    "Run a new Superset campaign to recreate the isolated dashboard and cache"
                )
            if suite == "indexing":
                raise ValueError(
                    "Run a new indexing campaign to rebuild identical starting states"
                )
            if suite == "partitioning":
                raise ValueError(
                    "Run a new partitioning campaign to rebuild both layouts"
                )
            if suite == "full-vs-incremental":
                raise ValueError(
                    "Run a new loading campaign to rebuild identical starting states"
                )
            if suite == "redis-caching":
                raise ValueError(
                    "Run a new Redis campaign to reproduce the paired cache state"
                )
            if suite != "postgres-vs-clickhouse":
                capacity(state["manifest"]["order_items"], args.allow_large)
                runner = (
                    file_campaign if suite == "csv-vs-parquet" else pipeline_campaign
                )
                print(runner(Path(state["dataset"]), state["settings"], campaign_id))
                return int(
                    read_json(Path("results/raw") / campaign_id / "campaign.json")[
                        "failed_samples"
                    ]
                    > 0
                )
            check_run(state["load"], state["settings"], args)
            print(run(state["load"], state["settings"], campaign_id))
            return int(
                read_json(Path("results/raw") / campaign_id / "campaign.json")[
                    "failed_samples"
                ]
                > 0
            )
        case "campaigns":
            for path in sorted(Path("results/raw").glob("*/campaign.json")):
                state = read_json(path)
                status = "finished" if "finished_at" in state else "incomplete"
                print(
                    state["id"],
                    state["started_at"],
                    state["settings"]["profile"],
                    status,
                )
        case "scenarios":
            descriptions = {
                "csv-vs-parquet": REGISTRY,
                "redis-caching": DESCRIPTION,
                "full-vs-incremental": LOADING_SCENARIOS,
                "partitioning": PARTITION_SCENARIOS,
                "indexing": INDEX_SCENARIOS,
                "superset-performance": SUPERSET_SCENARIOS,
                "pandas-vs-polars-vs-sql": {
                    name: task.description for name, task in TRANSFORMATIONS.items()
                },
                "postgres-vs-clickhouse": {
                    task.name: task.description for task in SCENARIOS.values()
                },
            }[args.suite]
            for name, description in descriptions.items():
                print(f"{name:20} {description}")
        case "report" | "charts":
            ids = [identifier(item) for item in args.campaign]
            suites = {
                read_json(Path("results/raw") / cid / "campaign.json")["settings"][
                    "suite"
                ]
                for cid in ids
            }
            if len(suites) != 1:
                raise ValueError("A report must contain campaigns from the same suite")
            output = getattr(args, "format", None)
            if suites == {"csv-vs-parquet"}:
                from data_platform_benchmarks.reporting.file_formats import file_report

                print(file_report(ids, output))
            elif suites == {"pandas-vs-polars-vs-sql"}:
                from data_platform_benchmarks.reporting.pipelines import pipeline_report

                print(pipeline_report(ids, output))
            elif suites == {"redis-caching"}:
                from data_platform_benchmarks.reporting.redis_cache import cache_report

                print(cache_report(ids, output))
            elif suites == {"full-vs-incremental"}:
                from data_platform_benchmarks.reporting.loading import loading_report

                print(loading_report(ids, output))
            elif suites == {"partitioning"}:
                from data_platform_benchmarks.reporting.partitioning import (
                    partition_report,
                )

                print(partition_report(ids, output))
            elif suites == {"indexing"}:
                from data_platform_benchmarks.reporting.indexing import indexing_report

                print(indexing_report(ids, output))
            elif suites == {"superset-performance"}:
                from data_platform_benchmarks.reporting.superset_dashboard import (
                    superset_report,
                )

                print(superset_report(ids, output))
            else:
                from data_platform_benchmarks.reporting.report import report

                print(report(ids, output))
    return 0


def main() -> int:
    args = parser().parse_args()
    load_dotenv(Path(".env"), override=False)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLog())
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    try:
        return execute(args)
    except KeyboardInterrupt:
        logging.error(
            "Interrupted. Use dpb campaigns and dpb resume for a started campaign."
        )
        return 130
    except Exception as error:
        logging.error("%s", error)
        print(f"dpb failed ({type(error).__name__})", file=sys.stderr)
        return 1
