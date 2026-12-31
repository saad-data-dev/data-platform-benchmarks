import base64
import html
import json
import shlex
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.metrics.statistics import summarize

PALETTE = {
    "csv": "#264b7c",
    "parquet-none": "#778591",
    "parquet-snappy": "#198274",
    "parquet-zstd": "#a65516",
}
METHOD = (
    "PyArrow scanned the same five non-null int64 columns in original row order. "
    "The suite compares a full scan, a single-column projection and an order ID range covering approximately "
    "5% of orders. All file variants were validated against CSV before timing. A streaming digest checked each "
    "measured result. Read time covers dataset and scanner creation and batch delivery. End-to-end "
    "time also includes result digest computation. Both measurements are client wall time. Parquet "
    "files use identical source rows, row-group size and encoding settings across codecs. "
    "Storage is logical file length, including format metadata."
)
LIMITS = (
    "The run used warmed files with uncontrolled Linux page cache. It characterizes this PyArrow implementation, "
    "schema, codec settings, row grouping and host. It provides no direct measurement of bytes read from disk. "
    "CSV-to-file ratios combine encoding and compression. Uncompressed-Parquet-to-file ratios isolate changes "
    "between the Parquet codec settings, with footer and metadata included. "
    "Source CSV generation and Parquet conversion were outside the read timer. "
    "Three statistics flags distinguish sparse samples: p50 below 20 observations, "
    "p95 below 400 and p99 below 2,000. Tail percentiles are descriptive."
)
INTERPRETATION = (
    "CSV is widely interoperable and human-readable. Parquet can reduce representation size and supports column "
    "projection and row-group pruning. The effect depends on data types, codec, physical clustering and row-group "
    "size. A ratio or median from this campaign describes the measured files and operations."
)


def aggregate_file(samples: list[dict], state: dict) -> list[dict]:
    groups = pd.DataFrame(samples).groupby(["scenario", "format"], sort=True)
    records = []
    for (scenario, variant), group in groups:
        successful = group[group.status == "ok"]
        read = successful["read_ms"].tolist() if "read_ms" in successful else []
        records.append(
            {
                "campaign": state["id"],
                "order_items": state["manifest"]["order_items"],
                "scenario": scenario,
                "format": variant,
                "n": len(read),
                "failures": len(group) - len(read),
                "failure_rate": (len(group) - len(read)) / len(group),
                "end_to_end_median_ms": summarize(successful["client_ms"].tolist())[
                    "median"
                ],
                **summarize(read),
            }
        )
    baseline = {row["scenario"]: row for row in records if row["format"] == "csv"}
    for row in records:
        csv = baseline.get(row["scenario"])
        row["csv_to_read_ratio"] = (
            csv["median"] / row["median"]
            if csv
            and not csv["failures"]
            and not row["failures"]
            and csv["median"] is not None
            and row["median"]
            else None
        )
    return records


def figures(directory: Path, aggregates: list[dict], states: list[dict]) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", context="paper")
    images = []
    for state in states:
        suffix = "" if len(states) == 1 else f"-{state['id'][:8]}"
        latency = pd.DataFrame(
            [
                row
                for row in aggregates
                if row["campaign"] == state["id"] and not row["failures"]
            ]
        )
        storage = pd.DataFrame(
            [
                {
                    "format": name,
                    "MiB": details["bytes"] / 1024**2,
                    "ratio": details["csv_to_file_ratio"],
                }
                for name, details in state["files"].items()
            ]
        )
        specs = [
            ("storage", storage, "MiB", "format", "File size", "MiB", False),
            (
                "compression",
                storage,
                "ratio",
                "format",
                "Storage ratio relative to CSV",
                "CSV bytes / file bytes",
                False,
            ),
        ]
        if not latency.empty:
            specs.append(
                (
                    "read-latency",
                    latency,
                    "median",
                    "scenario",
                    "Median scan latency",
                    "Milliseconds",
                    True,
                )
            )
        for filename, data, x, y, title, label, legend in specs:
            fig, ax = plt.subplots(figsize=(8, 3.8), layout="constrained")
            sns.barplot(
                data=data, x=x, y=y, hue="format", palette=PALETTE, legend=legend, ax=ax
            )
            if filename == "compression":
                ax.axvline(1, color="#333333", linestyle="--", linewidth=0.9)
            ax.set(
                title=f"{title} · {state['manifest']['order_items']:,} order items",
                xlabel=label,
                ylabel="",
            )
            sns.despine(ax=ax)
            for extension in ("png", "svg"):
                path = directory / f"{filename}{suffix}.{extension}"
                fig.savefig(path, dpi=300, bbox_inches="tight")
                if extension == "png":
                    images.append(path)
            plt.close(fig)
    return images


def table(frame: pd.DataFrame) -> str:
    keys = [str(key) for key in frame.columns]
    lines = [
        "| " + " | ".join(keys) + " |",
        "| " + " | ".join(["---"] * len(keys)) + " |",
    ]
    for row in frame.itertuples(index=False, name=None):
        values = [
            "—"
            if pd.isna(item)
            else f"{item:.5g}"
            if isinstance(item, float)
            else str(item)
            for item in row
        ]
        lines.append("| " + " | ".join(values) + " |")
    return "\n".join(lines)


def commands(state: dict) -> str:
    cfg = state["settings"]
    manifest = state["manifest"]
    rows, seed = manifest["order_items"], manifest["seed"]
    path = f"datasets/ecommerce-v{manifest['generator_version']}-{rows}-{seed}"
    large = ["--allow-large"] if rows >= 10_000_000 else []
    return "\n".join(
        [
            "uv sync --locked",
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
                    *large,
                ]
            ),
            shlex.join(
                [
                    "uv",
                    "run",
                    "dpb",
                    "benchmark",
                    "--suite",
                    "csv-vs-parquet",
                    "--data",
                    path,
                    "--profile",
                    cfg["profile"],
                    "--formats",
                    ",".join(cfg["formats"]),
                    "--scenarios",
                    ",".join(cfg["scenarios"]),
                    "--row-group-size",
                    str(cfg["row_group_size"]),
                    "--order",
                    cfg["order"],
                    "--order-seed",
                    str(cfg["order_seed"]),
                    "--repetitions",
                    str(cfg["repetitions"]),
                    "--warmups",
                    str(cfg["warmups"]),
                    *large,
                ]
            ),
            'uv run dpb report --campaign "$CAMPAIGN_ID"',
        ]
    )


def file_report(ids: list[str], output: str | None) -> Path:
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign IDs must be unique")
    slug = ids[0] if len(ids) == 1 else "comparison-" + "-".join(cid[:8] for cid in ids)
    report_dir = Path("results/reports") / slug
    chart_dir = Path("results/charts") / slug
    processed = Path("results/processed") / slug
    states, aggregates, storage = [], [], []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        states.append(state)
        aggregates.extend(aggregate_file(read_json(raw / "samples.json"), state))
        storage.extend(
            {"campaign": cid, "format": name, **info}
            for name, info in state["files"].items()
        )
    write_json(processed / "summary.json", aggregates)
    pd.DataFrame(aggregates).to_csv(processed / "summary.csv", index=False)
    write_json(processed / "storage.json", storage)
    pd.DataFrame(storage).to_csv(processed / "storage.csv", index=False)
    images = figures(chart_dir, aggregates, states)
    if output is None:
        return chart_dir

    title = "CSV vs Parquet benchmark"
    markdown = [
        f"# {title}",
        "## Methodology",
        METHOD,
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
        f"<h1>{title}</h1><h2>Methodology</h2><p>{METHOD}</p><h2>Experimental limits</h2><p>{LIMITS}</p>",
    ]
    for state in states:
        cid = state["id"]
        observed = [row for row in aggregates if row["campaign"] == cid]
        latency = pd.DataFrame(observed).reindex(
            columns=[
                "scenario",
                "format",
                "n",
                "failures",
                "min",
                "max",
                "mean",
                "median",
                "stdev",
                "p50",
                "p95",
                "p99",
                "end_to_end_median_ms",
                "csv_to_read_ratio",
            ]
        )
        sizes = pd.DataFrame(
            [row for row in storage if row["campaign"] == cid]
        ).reindex(
            columns=[
                "format",
                "bytes",
                "row_groups",
                "csv_to_file_ratio",
                "uncompressed_parquet_to_file_ratio",
            ]
        )
        provenance = json.dumps(state, indent=2)
        instructions = commands(state)
        markdown.extend(
            [
                f"## Campaign `{cid}`",
                "### Measured storage and compression",
                table(sizes),
                "### Measured read times in milliseconds",
                table(latency),
                "### Provenance",
                f"```json\n{provenance}\n```",
                "### Reproduction",
                "Reuse the dataset if it was already generated. Set `CAMPAIGN_ID` to the printed campaign ID.",
                f"```bash\n{instructions}\n```",
            ]
        )
        page.extend(
            [
                f"<h2>Campaign {cid}</h2><h3>Measured storage and compression</h3>",
                f"<div>{sizes.to_html(index=False, na_rep='—', float_format=lambda value: f'{value:.5g}')}</div>",
                "<h3>Measured read times in milliseconds</h3>",
                f"<div>{latency.to_html(index=False, na_rep='—', float_format=lambda value: f'{value:.5g}')}</div>",
                f"<details><summary>Provenance</summary><pre>{html.escape(provenance)}</pre></details>",
                "<h3>Reproduction</h3><p>Reuse an existing dataset. Set CAMPAIGN_ID to the printed campaign ID.</p>",
                f"<pre>{html.escape(instructions)}</pre>",
            ]
        )
    markdown += ["## Interpretation", INTERPRETATION, "## Figures"]
    page.append(f"<h2>Interpretation</h2><p>{INTERPRETATION}</p><h2>Figures</h2>")
    for path in images:
        markdown.append(f"![{path.stem}](../../charts/{slug}/{path.name})")
        image = base64.b64encode(path.read_bytes()).decode()
        page.append(f'<img alt="{path.stem}" src="data:image/png;base64,{image}">')
    report_dir.mkdir(parents=True, exist_ok=True)
    if output in ("markdown", "all"):
        (report_dir / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("html", "all"):
        (report_dir / "report.html").write_text("\n".join(page) + "</html>\n")
    return report_dir
