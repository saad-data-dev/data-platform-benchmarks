import base64
import html
import json
import shlex
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.metrics.statistics import summarize
from data_platform_benchmarks.reporting.file_formats import table

METHOD = (
    "The client requests order count and line revenue by customer from the same indexed PostgreSQL schema. "
    "The direct path performs a SQL read. Cache-aside checks Redis and queries PostgreSQL on a miss, "
    "then writes the serialized result with a TTL. Each paired trial replays the same ordered customer IDs "
    "for both modes and starts Redis in a fresh key prefix. PostgreSQL is warmed before the pair. "
    "The trace uses 80% requests from 16 hot keys at default settings; cold keys are unique per trial. "
    "Every timed result is compared with its direct SQL reference."
)
BOUNDARY = (
    "Client latency includes network round trips, SQL response decoding and Redis serialization or decoding "
    "as applicable. Connection setup, trace creation, validation and input loading are outside the timer. "
    "Cache hit rate is hits divided by completed lookups (hits plus misses). Lookup errors and failed requests "
    "are reported separately. Database query attempts count how often the client contacted PostgreSQL. "
    "Latency summaries use successful requests."
)
LIMITS = (
    "This serial, read-only Quick workload measures local Redis and PostgreSQL with pre-warmed PostgreSQL. "
    "A fresh Redis prefix provides a cold working set, while the host page cache remains uncontrolled. "
    "The trace and TTL drive the hit rate. Concurrent clients, writes, stale entries and eviction pressure "
    "require different experiments. Per-request tail percentiles follow the project's sample-count flags. "
    "Repeated keys and paired trials can create correlated observations."
)


def summarize_cache(
    samples: list[dict], campaign: str
) -> tuple[list[dict], list[dict]]:
    frame = pd.DataFrame(samples)
    groups, trials = [], []
    for (mode, state), group in frame.groupby(["mode", "cache_state"], sort=True):
        good = group[group.status == "ok"]
        groups.append(
            {
                "campaign": campaign,
                "mode": mode,
                "cache_state": state,
                "requests": len(group),
                "failures": len(group) - len(good),
                **summarize(good.client_ms.tolist()),
            }
        )
    for (trial, mode), group in frame.groupby(["trial", "mode"], sort=True):
        trials.append({"trial": int(trial), **outcomes(group, campaign, mode)})
    totals = []
    for mode, group in frame.groupby("mode", sort=True):
        stats = summarize(group.loc[group.status == "ok", "client_ms"].tolist())
        totals.append({**outcomes(group, campaign, mode), **stats})
    return [*totals, *groups], trials


def outcomes(rows: pd.DataFrame, campaign: str, mode: str) -> dict:
    hits = int((rows.cache_state == "hit").sum())
    misses = int((rows.cache_state == "miss").sum())
    successful = int((rows.status == "ok").sum())
    return {
        "campaign": campaign,
        "mode": mode,
        "requests": len(rows),
        "successful": successful,
        "failures": len(rows) - successful,
        "request_success_pct": 100 * successful / len(rows),
        "hits": hits,
        "misses": misses,
        "lookup_errors": int((rows.cache_state == "lookup_error").sum()),
        "hit_rate_pct": 100 * hits / (hits + misses) if hits + misses else None,
        "database_attempts": int(rows.db_attempted.sum()),
    }


def figures(
    directory: Path,
    totals: pd.DataFrame,
    outcomes: pd.DataFrame,
    trials: pd.DataFrame,
    ids: list[str],
) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    images = []
    for cid in ids:
        suffix = "" if len(ids) == 1 else f"-{cid[:8]}"
        summary = totals[totals.campaign == cid]
        detail = outcomes[outcomes.campaign == cid]
        cache = trials[(trials.campaign == cid) & (trials["mode"] == "redis-cache")]

        fig, axis = plt.subplots(figsize=(8, 3.6), layout="constrained")
        points = [
            (
                "PostgreSQL only",
                summary.loc[summary["mode"] == "postgres-only", "median"],
            ),
            (
                "Redis cache-aside",
                summary.loc[summary["mode"] == "redis-cache", "median"],
            ),
            ("Redis hit", detail.loc[detail.cache_state == "hit", "median"]),
            ("Redis miss", detail.loc[detail.cache_state == "miss", "median"]),
        ]
        measured = [
            (name, float(values.iloc[0]))
            for name, values in points
            if not values.dropna().empty
        ]
        if measured:
            axis.barh(
                [label for label, _ in measured],
                [value for _, value in measured],
                color="#247966",
            )
        axis.invert_yaxis()
        axis.set(title="Median successful client latency", xlabel="Milliseconds")
        save_figure(fig, directory, f"latency{suffix}", images)

        fig, axis = plt.subplots(figsize=(8, 3.6), layout="constrained")
        rates = cache.dropna(subset=["hit_rate_pct"])
        axis.bar(rates.trial, rates.hit_rate_pct, color="#264b7c")
        axis.set_xticks(rates.trial)
        axis.set(
            title="Redis cache hit rate by paired trial",
            xlabel="Trial index",
            ylabel="Hit rate (%)",
            ylim=(0, 100),
        )
        save_figure(fig, directory, f"hit-rate{suffix}", images)
    return images


def save_figure(fig, directory: Path, name: str, images: list[Path]) -> None:
    for extension in ("png", "svg"):
        path = directory / f"{name}.{extension}"
        fig.savefig(path, dpi=300, bbox_inches="tight")
        if extension == "png":
            images.append(path)
    plt.close(fig)


def reproduce(state: dict) -> str:
    settings, manifest = state["settings"], state["manifest"]
    rows, seed = manifest["order_items"], manifest["seed"]
    path = f"datasets/ecommerce-v{manifest['generator_version']}-{rows}-{seed}"
    compose = state["redis"]["allocation"] is not None
    start = (
        ["docker compose --profile cache up -d --wait postgres redis"]
        if compose
        else [
            "# Start native Redis with the version and configuration in campaign provenance.",
            f"export DPB_REDIS_PORT={state['redis']['port']}",
            "docker compose up -d --wait postgres",
        ]
    )
    stop = (
        "docker compose --profile cache stop postgres redis"
        if compose
        else "docker compose stop postgres"
    )
    return "\n".join(
        [
            "uv sync --locked",
            *start,
            shlex.join(
                [
                    "uv",
                    "run",
                    "dpb",
                    "generate",
                    "--rows",
                    str(rows),
                    "--seed",
                    str(seed),
                ]
            ),
            shlex.join(
                [
                    "uv",
                    "run",
                    "dpb",
                    "benchmark",
                    "--suite",
                    "redis-caching",
                    "--profile",
                    "quick",
                    "--data",
                    path,
                    "--requests",
                    str(settings["requests"]),
                    "--ttl",
                    str(settings["ttl"]),
                    "--warmups",
                    str(settings["warmups"]),
                    "--repetitions",
                    str(settings["repetitions"]),
                    "--timeout",
                    str(settings["timeout"]),
                    "--order",
                    settings["order"],
                    "--order-seed",
                    str(settings["order_seed"]),
                ]
            ),
            'uv run dpb report --campaign "$CAMPAIGN_ID"',
            stop,
        ]
    )


def cache_report(ids: list[str], output: str | None) -> Path:
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign IDs must be unique")
    slug = ids[0] if len(ids) == 1 else "comparison-" + "-".join(cid[:8] for cid in ids)
    processed, chart_dir, report_dir = (
        Path("results") / part / slug for part in ("processed", "charts", "reports")
    )
    states, totals, breakdown, by_trial = [], [], [], []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        stats, trials = summarize_cache(read_json(raw / "samples.json"), cid)
        states.append(state)
        totals.extend(row for row in stats if "cache_state" not in row)
        breakdown.extend(row for row in stats if "cache_state" in row)
        by_trial.extend(trials)
    total_frame, detail_frame, trials_frame = map(
        pd.DataFrame, (totals, breakdown, by_trial)
    )
    for name, rows, frame in (
        ("summary", totals, total_frame),
        ("cache-outcomes", breakdown, detail_frame),
        ("trials", by_trial, trials_frame),
    ):
        write_json(processed / f"{name}.json", rows)
        frame.to_csv(processed / f"{name}.csv", index=False)
    charts = figures(chart_dir, total_frame, detail_frame, trials_frame, ids)
    if output is None:
        return chart_dir

    title = "Redis cache-aside vs PostgreSQL only"
    markdown = [
        f"# {title}",
        "## Methodology",
        METHOD,
        BOUNDARY,
        "## Experimental limits",
        LIMITS,
    ]
    page = [
        "<!doctype html><html lang='en'><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>{title}</title><style>",
        "body{max-width:1150px;margin:2rem auto;padding:0 1rem;font:16px system-ui;color:#172c40}",
        "div,pre{overflow:auto}pre{padding:1rem;background:#eef3f7}img{max-width:100%}",
        "table{border-collapse:collapse}td,th{padding:.35rem;border:1px solid #ddd}</style>",
        f"<h1>{title}</h1><h2>Methodology</h2><p>{METHOD}</p><p>{BOUNDARY}</p><h2>Experimental limits</h2><p>{LIMITS}</p>",
    ]
    for state in states:
        cid = state["id"]
        path_metrics = total_frame.loc[total_frame.campaign == cid].reindex(
            columns=[
                "mode",
                "requests",
                "successful",
                "failures",
                "request_success_pct",
                "hits",
                "misses",
                "lookup_errors",
                "hit_rate_pct",
                "database_attempts",
                "median",
                "p95",
                "p99",
                "p95_flag",
                "p99_flag",
            ]
        )
        detail = detail_frame.loc[detail_frame.campaign == cid].reindex(
            columns=[
                "mode",
                "cache_state",
                "requests",
                "failures",
                "min",
                "mean",
                "median",
                "max",
                "stdev",
                "p50",
                "p95",
                "p99",
            ]
        )
        trials = trials_frame.loc[trials_frame.campaign == cid].drop(columns="campaign")
        markdown.append(f"## Campaign `{cid}`")
        page.append(f"<h2>Campaign {cid}</h2>")
        for heading, frame in (
            ("Per-mode results and latency in milliseconds", path_metrics),
            ("Hit, miss and bypass latency in milliseconds", detail),
            ("Outcomes by paired trial", trials),
        ):
            markdown.extend([f"### {heading}", table(frame)])
            page.extend(
                [
                    f"<h3>{heading}</h3>",
                    f"<div>{frame.to_html(index=False, na_rep='—', float_format=lambda v: f'{v:.5g}')}</div>",
                ]
            )
        context, commands = json.dumps(state, indent=2), reproduce(state)
        markdown.extend(
            [
                "### Provenance",
                f"```json\n{context}\n```",
                "### Reproduction",
                "Reuse a previously generated dataset. Set `CAMPAIGN_ID` to the benchmark output.",
                f"```bash\n{commands}\n```",
            ]
        )
        page.extend(
            [
                f"<details><summary>Provenance</summary><pre>{html.escape(context)}</pre></details>",
                "<h3>Reproduction</h3><p>Reuse a previously generated dataset. Set CAMPAIGN_ID to the benchmark output.</p>",
                f"<pre>{html.escape(commands)}</pre>",
            ]
        )
    markdown.append("## Figures")
    page.append("<h2>Figures</h2>")
    for chart in charts:
        markdown.append(f"![{chart.stem}](../../charts/{slug}/{chart.name})")
        image = base64.b64encode(chart.read_bytes()).decode()
        page.append(f'<img alt="{chart.stem}" src="data:image/png;base64,{image}">')
    report_dir.mkdir(parents=True, exist_ok=True)
    if output in ("all", "markdown"):
        (report_dir / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("all", "html"):
        (report_dir / "report.html").write_text("\n".join(page) + "</html>\n")
    return report_dir
