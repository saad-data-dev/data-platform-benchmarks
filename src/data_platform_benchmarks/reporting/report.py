import base64
import html
import json
import logging
import shlex
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.metrics.statistics import summarize

MIB = 1024**2
PALETTE = {"postgres": "#264b7c", "clickhouse": "#a65516"}


def aggregate(samples: list[dict], state: dict) -> list[dict]:
    grouped = pd.DataFrame(samples).groupby(["scenario", "engine"], sort=True)
    aggregates = []
    for (scenario, engine), all_rows in grouped:
        good = all_rows[all_rows.status == "ok"]
        batches = all_rows.drop_duplicates("batch")
        qps = len(good) / batches.batch_seconds.sum()
        record = {
            "campaign": state["id"],
            "order_items": state["load"]["manifest"]["order_items"],
            "scenario": scenario,
            "engine": engine,
            "n": len(good),
            "failures": len(all_rows) - len(good),
            "failure_rate": 1 - len(good) / len(all_rows),
            "successful_batch_qps": float(qps),
            **summarize(good.client_ms.tolist()),
        }
        for name in (
            "server_ms",
            "server_peak_memory_bytes",
            "server_cpu_ms",
            "server_read_bytes",
        ):
            values = good[name].dropna().tolist() if name in good else []
            record[f"{name}_median"] = summarize(values)["median"]
            record[f"{name}_n"] = len(values)
        aggregates.append(record)
    return aggregates


def comparable(states: list[dict]) -> bool:
    def context(state):
        settings = {
            key: value for key, value in state["settings"].items() if key != "profile"
        }
        engines = {
            name: {key: value[key] for key in ("version", "settings", "allocation")}
            for name, value in state["engine_state"].items()
        }
        for engine in engines.values():
            if engine["allocation"]:
                engine["allocation"] = {
                    key: value
                    for key, value in engine["allocation"].items()
                    if key != "container"
                }
        keys = (
            "os",
            "python",
            "cpu_model",
            "logical_cpus_available",
            "MemTotal",
            "packages",
        )
        return (
            settings,
            engines,
            {key: state["hardware"][key] for key in keys},
            state["source"],
            state["load"]["manifest"]["seed"],
        )

    return all(context(state) == context(states[0]) for state in states[1:])


def charts(directory: Path, data: pd.DataFrame, states: list[dict]) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    sns.set_theme(style="whitegrid", context="paper")
    outputs = []

    def finish(fig, axis, name, title, xlabel):
        axis.set(title=title, xlabel=xlabel, ylabel="")
        sns.despine(fig=fig)
        fig.tight_layout()
        for extension in ("png", "svg"):
            path = directory / f"{name}.{extension}"
            fig.savefig(path, dpi=300, bbox_inches="tight")
            if extension == "png":
                outputs.append(path)
        plt.close(fig)

    for state in states:
        cid = state["id"]
        suffix = "" if len(states) == 1 else f"-{cid[:8]}"
        subset = data[data.campaign == cid]
        clean = subset[(subset.n > 0) & (subset.failures == 0)].copy()
        if not clean.empty:
            fig, ax = plt.subplots(figsize=(9, 6))
            sns.barplot(
                data=clean,
                x="median",
                y="scenario",
                hue="engine",
                palette=PALETTE,
                ax=ax,
            )
            ax.set_xscale("log")
            finish(
                fig,
                ax,
                f"latency{suffix}",
                "Median client query latency",
                "Milliseconds (log scale)",
            )
        observed = clean.dropna(subset=["server_peak_memory_bytes_median"]).copy()
        if not observed.empty:
            observed["memory_mib"] = observed.server_peak_memory_bytes_median / MIB
            fig, ax = plt.subplots(figsize=(9, 6))
            sns.barplot(
                data=observed,
                x="memory_mib",
                y="scenario",
                hue="engine",
                palette=PALETTE,
                ax=ax,
            )
            finish(
                fig,
                ax,
                f"memory{suffix}",
                "Median server-tracked query peak",
                "MiB (available engines)",
            )
        container = state.get("container_observations", {})
        if container:
            peaks = pd.DataFrame(
                [
                    {"engine": engine, "MiB": item["peak_sampled_memory_bytes"] / MIB}
                    for engine, item in container.items()
                ]
            )
            fig, ax = plt.subplots(figsize=(7, 2.5))
            sns.barplot(
                data=peaks,
                x="MiB",
                y="engine",
                hue="engine",
                palette=PALETTE,
                legend=False,
                ax=ax,
            )
            finish(
                fig,
                ax,
                f"container-memory{suffix}",
                "Peak sampled container memory",
                "MiB",
            )
        storage = pd.DataFrame(
            [
                {"engine": name, "MiB": values["storage_bytes"] / MIB}
                for name, values in state["engine_state"].items()
            ]
        )
        fig, ax = plt.subplots(figsize=(7, 2.5))
        sns.barplot(
            data=storage,
            x="MiB",
            y="engine",
            hue="engine",
            palette=PALETTE,
            legend=False,
            ax=ax,
        )
        finish(fig, ax, f"storage{suffix}", "Database-reported table storage", "MiB")
        pivot = clean.pivot(
            index="scenario", columns="engine", values="median"
        ).dropna()
        if set(pivot.columns) == set(PALETTE) and not pivot.empty:
            ratio = (pivot.postgres / pivot.clickhouse).sort_values()
            fig, ax = plt.subplots(figsize=(9, 6))
            ax.barh(ratio.index, ratio.values, color="#386d77")
            ax.axvline(1, color="#222222", linestyle="--")
            ax.set_xscale("log")
            finish(
                fig,
                ax,
                f"ratio{suffix}",
                "Observed median latency ratio",
                "PostgreSQL / ClickHouse (log scale)",
            )
    if data.order_items.nunique() > 1 and comparable(states):
        clean = data[(data.n > 0) & (data.failures == 0)]
        if not clean.empty:
            grid = sns.relplot(
                data=clean,
                x="order_items",
                y="median",
                col="scenario",
                hue="engine",
                kind="line",
                estimator=None,
                units="campaign",
                col_wrap=4,
                marker="o",
                palette=PALETTE,
                facet_kws={"sharey": False},
            )
            # Each campaign contributes one point per scenario. Connect only unique volume points.
            for scenario, axis in grid.axes_dict.items():
                for engine, group in clean[clean.scenario == scenario].groupby(
                    "engine"
                ):
                    if group.order_items.is_unique:
                        group = group.sort_values("order_items")
                        axis.plot(
                            group.order_items,
                            group["median"],
                            color=PALETTE[engine],
                            alpha=0.65,
                        )
                axis.set(xscale="log", yscale="log")
            grid.set_axis_labels("Order items", "Median client ms")
            for extension in ("png", "svg"):
                path = directory / f"scaling.{extension}"
                grid.savefig(path, dpi=300, bbox_inches="tight")
                if extension == "png":
                    outputs.append(path)
            plt.close(grid.figure)
    return outputs


def reproduction(state: dict) -> str:
    def shell(words):
        return shlex.join(str(word) for word in words)

    settings = state["settings"]
    dataset = state["load"]["manifest"]
    data = f"datasets/ecommerce-v{dataset['generator_version']}-{dataset['order_items']}-{dataset['seed']}"
    cpus = memory = None
    allocation = next(iter(state["engine_state"].values()))["allocation"]
    if allocation:
        cpus, memory = allocation["cpus"], allocation["memory_bytes"] // MIB
    infra = "uv run dpb infrastructure start"
    if cpus and memory:
        infra += f" --cpus {cpus} --memory {memory}m"
    large = ["--allow-large"] if dataset["order_items"] >= 10_000_000 else []
    select = ["--engines", ",".join(settings["engines"])]
    load = ["--data", data, "--layout", settings["layout"]]
    flags = []
    for key in (
        "profile",
        "cache",
        "order",
        "order_seed",
        "warmups",
        "repetitions",
        "concurrency",
        "timeout",
        "threads",
    ):
        flags.extend(["--" + key.replace("_", "-"), settings[key]])
    if settings.get("container_sample_seconds"):
        flags.extend(
            ["--container-sample-seconds", settings["container_sample_seconds"]]
        )
    if settings.get("runtime_note"):
        flags.extend(["--runtime-note", settings["runtime_note"]])
    if settings["profile"] == "stress":
        flags.append("--allow-stress")
    return "\n".join(
        [
            "uv sync --locked",
            infra,
            shell(
                [
                    "uv",
                    "run",
                    "dpb",
                    "generate",
                    "--rows",
                    dataset["order_items"],
                    "--seed",
                    dataset["seed"],
                    *large,
                ]
            ),
            shell(["uv", "run", "dpb", "load", *load, *select, *large]),
            shell(
                [
                    "uv",
                    "run",
                    "dpb",
                    "benchmark",
                    *load,
                    *select,
                    "--scenarios",
                    ",".join(settings["scenarios"]),
                    *flags,
                    *large,
                ]
            ),
            'uv run dpb report --campaign "$CAMPAIGN_ID"',
        ]
    )


def report(ids: list[str], output: str | None) -> Path:
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign IDs must be unique")
    name = (
        ids[0] if len(ids) == 1 else "comparison-" + "-".join(item[:8] for item in ids)
    )
    report_dir = Path("results/reports") / name
    chart_dir = Path("results/charts") / name
    processed = Path("results/processed") / name
    states, summary = [], []
    for cid in ids:
        root = Path("results/raw") / cid
        state = read_json(root / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        states.append(state)
        summary.extend(aggregate(read_json(root / "samples.json"), state))
    data = pd.DataFrame(summary)
    write_json(processed / "summary.json", summary)
    data.to_csv(processed / "summary.csv", index=False)
    images = charts(chart_dir, data, states)
    if output is None:
        return chart_dir

    opening = (
        "Client latency measures query dispatch through complete response decoding on an existing connection. "
        "Warm-ups and result hashing are outside this interval. Batch throughput includes scheduling and result "
        "validation and counts successful requests only. Ratios describe these campaigns. "
        "Server telemetry uses ClickHouse query logs where available. PostgreSQL per-query CPU, duration and "
        "peak memory are unavailable in this instrumentation. Storage covers active table data and indexes "
        "as reported by each engine. It excludes WAL, server logs and filesystem overhead. "
        "Client ingestion throughput uses the sum of table transfer/commit times. "
        "The CSV-to-table storage ratio compares source CSV bytes with database table bytes. "
        "The ClickHouse payload compression ratio divides uncompressed by compressed part payload bytes. "
        "Optional Docker samples describe whole-container CPU and memory. A sampled peak can miss transients. "
        "The load-and-validate duration also includes initialization, index maintenance and checks."
    )
    limits = (
        "Warm-cache describes repeated queries against a running server. Engine restart clears server process state "
        "but leaves the Linux page cache uncontrolled. A verified OS-cold claim requires separate experimental controls. "
        "Background work, memory pressure, driver protocols, physical layout, durability and planner behavior can affect the results. "
        "P50 is flagged below 20 observations, p95 below 400 and p99 below 2,000. Tail thresholds target 20 expected tail observations. "
        "These flags are descriptive and do not account for correlation or provide confidence intervals. "
        "Sample standard deviation requires at least two successful requests."
    )
    interpretation = (
        "A row store can be a suitable choice when transactional integrity and indexed access are important. "
        "Column-oriented storage can favor analytical queries projecting a small subset of columns. "
        "Query selectivity, group cardinality, join size and transfer volume can shift the observed trade-offs. "
        "These are architectural hypotheses. The measurements above do not isolate the effect of any single mechanism."
    )
    scaling = (
        "This report includes matched multi-volume observations."
        if data.order_items.nunique() > 1 and comparable(states)
        else "A scaling curve requires multiple volumes measured under matching settings, seed, software and hardware context."
    )
    fields = [
        "scenario",
        "engine",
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
        "successful_batch_qps",
        "server_ms_median",
        "server_peak_memory_bytes_median",
    ]
    markdown = [
        "# PostgreSQL and ClickHouse analytical benchmark",
        "## Methodology",
        opening,
        "## Experimental limits",
        limits,
        scaling,
    ]
    page = [
        "<!doctype html><html lang='en'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>",
        "<title>Data Platform Benchmarks</title><style>body{max-width:1150px;margin:2rem auto;padding:0 1rem;font:16px system-ui;color:#172c40}pre{background:#eef3f7;padding:1rem;overflow:auto}img{max-width:100%}table{border-collapse:collapse}td,th{border:1px solid #ddd;padding:.35rem}div{overflow:auto}</style>",
        "<h1>PostgreSQL and ClickHouse analytical benchmark</h1>",
        f"<h2>Methodology</h2><p>{opening}</p><h2>Experimental limits</h2><p>{limits}</p><p>{scaling}</p>",
    ]
    for state in states:
        cid = state["id"]
        frame = data.loc[data.campaign == cid].reindex(columns=fields)
        tags = [
            "| " + " | ".join(fields) + " |",
            "| " + " | ".join(["---"] * len(fields)) + " |",
        ]
        for row in frame.itertuples(index=False, name=None):
            tags.append(
                "| "
                + " | ".join(
                    "—"
                    if pd.isna(value)
                    else f"{value:.4g}"
                    if isinstance(value, float)
                    else str(value)
                    for value in row
                )
                + " |"
            )
        context = {key: value for key, value in state.items() if key != "source"}
        context["source_file_sha256"] = state["source"]
        metadata = json.dumps(context, indent=2)
        verified = state["matched_container_limits"]
        control = (
            "Matching configured Docker CPU and memory limits were verified."
            if verified
            else "Matching container resource limits could not be verified. Cross-engine ratios are observational."
        )
        commands = reproduction(state)
        markdown += [
            f"## Campaign `{cid}`",
            control,
            "### Measured observations",
            "\n".join(tags),
            "### Context and provenance",
            f"```json\n{metadata}\n```",
            "### Reproduction",
            "Set `CAMPAIGN_ID` to the ID printed by the benchmark.",
            "Compose commands reproduce the workload. Match the recorded engine runtime, layout and host controls to reproduce the conditions.",
            f"```bash\n{commands}\n```",
        ]
        page += [
            f"<h2>Campaign {cid}</h2><p>{control}</p><h3>Measured observations</h3>",
            f"<div>{frame.to_html(index=False, na_rep='—', float_format=lambda value: f'{value:.4g}')}</div>",
            f"<details><summary>Context and provenance</summary><pre>{html.escape(metadata)}</pre></details>",
            "<h3>Reproduction</h3><p>Set CAMPAIGN_ID to the ID printed by the benchmark. "
            "Match the recorded engine runtime, layout and host controls to reproduce the conditions.</p>",
            f"<pre>{html.escape(commands)}</pre>",
        ]
    markdown += ["## Interpretation", interpretation, "## Figures"]
    page += [f"<h2>Interpretation</h2><p>{interpretation}</p><h2>Figures</h2>"]
    for path in images:
        markdown.append(f"![{path.stem}](../../charts/{name}/{path.name})")
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        page.append(f'<img src="data:image/png;base64,{encoded}" alt="{path.stem}">')
    report_dir.mkdir(parents=True, exist_ok=True)
    if output in ("markdown", "all"):
        (report_dir / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("html", "all"):
        (report_dir / "report.html").write_text("\n".join(page) + "</html>\n")
    logging.info("report_complete campaign=%s", name)
    return report_dir
