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
from data_platform_benchmarks.reporting.file_formats import table

LABELS = {"pandas": "Pandas", "polars": "Polars", "postgres": "PostgreSQL SQL"}
COLORS = {"Pandas": "#264b7c", "Polars": "#a65516", "PostgreSQL SQL": "#247966"}
METHOD = (
    "Every approach prepares the same six checksummed CSV tables. Pandas and Polars parse and materialize "
    "resident typed frames. PostgreSQL uses COPY into a fresh reference schema, including constraints, "
    "ANALYZE and row-count checks. The report records one preparation measurement per approach. "
    "Timed transformations reuse prepared inputs and materialize the entire ordered output as Python tuples. "
    "Polars includes lazy planning and collection. PostgreSQL includes planning, execution, loopback transport "
    "and fetch on an open connection. Exact ordered row digests are checked before timing and after every sample."
)
LIMITS = (
    "Warm inputs and seeded batch order improve repeatability. Linux cache residency, system load, "
    "database background work and the Python materialization cost remain part of the observed context. "
    "The SQL comparison uses PostgreSQL on the recorded host and runtime. The Python libraries and "
    "PostgreSQL have different memory models and resource boundaries. PostgreSQL query-worker parallelism "
    "is disabled for this session. The Polars pool size and Docker allocation are recorded. "
    "Client wall time is the common timing boundary. Database-only execution and pure operator timing "
    "would require separate measurements. Sample flags use thresholds of 20 for p50, 400 for p95 and 2,000 for p99."
)
INTERPRETATION = (
    "Inputs already in Python can favor a DataFrame transformation. A database can keep resident data, constraints, "
    "and indexes available across workloads and return compact aggregates. Materializing a larger result can "
    "increase client conversion or transport costs. Compare the preparation costs and per-scenario medians "
    "against the expected input location and output size of the target workflow."
)


def aggregate(samples: list[dict], state: dict) -> list[dict]:
    records = []
    for (scenario, approach), group in pd.DataFrame(samples).groupby(
        ["scenario", "approach"], sort=True
    ):
        good = group[group.status == "ok"]
        records.append(
            {
                "campaign": state["id"],
                "order_items": state["manifest"]["order_items"],
                "scenario": scenario,
                "approach": LABELS[approach],
                "output_rows": state["validation"][scenario][approach]["rows"],
                "n": len(good),
                "failures": len(group) - len(good),
                "failure_rate": (len(group) - len(good)) / len(group),
                **summarize(good.client_ms.tolist()),
            }
        )
    return records


def figures(
    directory: Path, summary: pd.DataFrame, prep: pd.DataFrame, ids: list[str]
) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", context="paper")
    images = []
    for cid in ids:
        suffix = "" if len(ids) == 1 else f"-{cid[:8]}"
        clean = summary[
            (summary.campaign == cid) & (summary.failures == 0) & (summary.n > 0)
        ]
        preparation = prep[(prep.campaign == cid) & (prep.segment == 1)]
        figures = [
            (
                "preparation",
                preparation,
                "seconds",
                "approach",
                "Input preparation",
                "Seconds",
                False,
            ),
        ]
        if not clean.empty:
            figures.append(
                (
                    "latency",
                    clean,
                    "median",
                    "scenario",
                    "Median transformation latency",
                    "Milliseconds",
                    True,
                )
            )
        for filename, frame, x, y, title, xlabel, legend in figures:
            fig, axis = plt.subplots(figsize=(8.3, 3.6), layout="constrained")
            sns.barplot(
                data=frame,
                x=x,
                y=y,
                hue="approach",
                palette=COLORS,
                legend=legend,
                ax=axis,
            )
            axis.set(title=title, xlabel=xlabel, ylabel="")
            sns.despine(ax=axis)
            for extension in ("png", "svg"):
                path = directory / f"{filename}{suffix}.{extension}"
                fig.savefig(path, dpi=300, bbox_inches="tight")
                if extension == "png":
                    images.append(path)
            plt.close(fig)
    return images


def reproduce(state: dict) -> str:
    cfg = state["settings"]
    data = state["manifest"]
    volume, seed = str(data["order_items"]), str(data["seed"])
    directory = f"datasets/ecommerce-v{data['generator_version']}-{volume}-{seed}"
    return "\n".join(
        [
            "uv sync --locked",
            "docker compose up -d --wait postgres",
            shlex.join(
                ["uv", "run", "dpb", "generate", "--rows", volume, "--seed", seed]
            ),
            shlex.join(
                [
                    f"POLARS_MAX_THREADS={state['polars_threads']}",
                    "uv",
                    "run",
                    "dpb",
                    "benchmark",
                    "--suite",
                    "pandas-vs-polars-vs-sql",
                    "--profile",
                    "quick",
                    "--data",
                    directory,
                    "--warmups",
                    str(cfg["warmups"]),
                    "--repetitions",
                    str(cfg["repetitions"]),
                    "--scenarios",
                    ",".join(cfg["scenarios"]),
                    "--order",
                    cfg["order"],
                    "--order-seed",
                    str(cfg["order_seed"]),
                    "--timeout",
                    str(cfg["timeout"]),
                ]
            ),
            'uv run dpb report --campaign "$CAMPAIGN_ID"',
            "docker compose stop postgres",
        ]
    )


def pipeline_report(ids: list[str], output: str | None) -> Path:
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign IDs must be unique")
    slug = ids[0] if len(ids) == 1 else "comparison-" + "-".join(cid[:8] for cid in ids)
    chart_dir = Path("results/charts") / slug
    report_dir = Path("results/reports") / slug
    processed = Path("results/processed") / slug
    states, observations, preparation = [], [], []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        states.append(state)
        observations.extend(aggregate(read_json(raw / "samples.json"), state))
        for segment, record in enumerate(state["preparation"], start=1):
            for engine, label in LABELS.items():
                if f"{engine}_seconds" in record:
                    preparation.append(
                        {
                            "campaign": cid,
                            "segment": segment,
                            "approach": label,
                            "seconds": record[f"{engine}_seconds"],
                        }
                    )
    summary = pd.DataFrame(observations)
    prep = pd.DataFrame(preparation)
    write_json(processed / "summary.json", observations)
    write_json(processed / "preparation.json", preparation)
    summary.to_csv(processed / "summary.csv", index=False)
    prep.to_csv(processed / "preparation.csv", index=False)
    images = figures(chart_dir, summary, prep, ids)
    if output is None:
        return chart_dir

    title = "Pandas vs Polars vs PostgreSQL SQL"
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
        samples = summary.loc[summary.campaign == cid].reindex(
            columns=[
                "scenario",
                "approach",
                "output_rows",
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
                "p50_flag",
                "p95_flag",
                "p99_flag",
            ]
        )
        prepared = prep.loc[prep.campaign == cid, ["segment", "approach", "seconds"]]
        validated = pd.DataFrame(
            [
                {
                    "scenario": name,
                    "equivalent": len({item["sha256"] for item in checks.values()})
                    == 1,
                    "rows": checks["pandas"]["rows"],
                }
                for name, checks in state["validation"].items()
            ]
        )
        context = json.dumps(state, indent=2)
        commands = reproduce(state)
        markdown.extend(
            [
                f"## Campaign `{cid}`",
                "### Exact result validation",
                table(validated),
                "### Measured input preparation in seconds",
                table(prepared),
                "### Measured transformation latency in milliseconds",
                table(samples),
                "### Provenance",
                f"```json\n{context}\n```",
                "### Reproduction",
                "Reuse an existing dataset. Set `CAMPAIGN_ID` to the campaign ID printed by the benchmark.",
                f"```bash\n{commands}\n```",
            ]
        )
        page.extend(
            [
                f"<h2>Campaign {cid}</h2><h3>Exact result validation</h3>",
                f"<div>{validated.to_html(index=False)}</div>",
                "<h3>Measured input preparation in seconds</h3>",
                f"<div>{prepared.to_html(index=False, float_format=lambda value: f'{value:.5g}')}</div>",
                "<h3>Measured transformation latency in milliseconds</h3>",
                f"<div>{samples.to_html(index=False, na_rep='—', float_format=lambda value: f'{value:.5g}')}</div>",
                f"<details><summary>Provenance</summary><pre>{html.escape(context)}</pre></details>",
                "<h3>Reproduction</h3><p>Reuse an existing dataset. Set CAMPAIGN_ID to the printed campaign ID.</p>",
                f"<pre>{html.escape(commands)}</pre>",
            ]
        )
    markdown += ["## Interpretation", INTERPRETATION, "## Figures"]
    page.append(f"<h2>Interpretation</h2><p>{INTERPRETATION}</p><h2>Figures</h2>")
    for path in images:
        markdown.append(f"![{path.stem}](../../charts/{slug}/{path.name})")
        encoded = base64.b64encode(path.read_bytes()).decode()
        page.append(f'<img alt="{path.stem}" src="data:image/png;base64,{encoded}">')
    report_dir.mkdir(parents=True, exist_ok=True)
    if output in ("all", "markdown"):
        (report_dir / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("all", "html"):
        (report_dir / "report.html").write_text("\n".join(page) + "</html>\n")
    return report_dir
