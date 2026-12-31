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

TITLE = "Full vs Incremental Loading"
METHOD = (
    "PostgreSQL starts each sample from the same indexed order-item baseline. A full refresh truncates the "
    "target and inserts the staged snapshot. An incremental load applies staged deletes, updates and inserts. "
    "Both strategies use one transaction. Client time includes execution and commit. Input transfer, staging, "
    "target reset, ANALYZE and validation are outside the measured boundary. Each result is checked against "
    "the expected snapshot with EXCEPT ALL in both directions and verified affected-row counts."
)
LIMITS = (
    "This is a single-table, warm, serial PostgreSQL experiment using pre-staged data. It measures "
    "neither upstream change capture nor downstream read availability. Full refresh uses TRUNCATE and loads "
    "a logged table with a primary key. The benchmark does not measure WAL bytes, index maintenance over "
    "many increments, or concurrent locking. Timing distributions remain descriptive at Quick sample counts."
)


def loading_report(ids: list[str], output: str | None) -> Path:
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign IDs must be unique")
    slug = ids[0] if len(ids) == 1 else "comparison-" + "-".join(cid[:8] for cid in ids)
    processed, chart_dir, report_dir = (
        Path("results") / part / slug for part in ("processed", "charts", "reports")
    )
    chart_dir.mkdir(parents=True, exist_ok=True)
    processed.mkdir(parents=True, exist_ok=True)
    markdown = [
        f"# {TITLE}",
        "## Methodology",
        METHOD,
        "## Experimental limits",
        LIMITS,
    ]
    page = [
        f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{TITLE}</title>",
        "<style>body{max-width:1060px;margin:2rem auto;padding:0 1rem;font:16px system-ui;color:#172c40}"
        "img{max-width:100%}div,pre{overflow:auto}td,th{padding:.35rem;border:1px solid #ddd}"
        "table{border-collapse:collapse}</style>",
        f"<h1>{TITLE}</h1><h2>Methodology</h2><p>{METHOD}</p><h2>Experimental limits</h2><p>{LIMITS}</p>",
    ]
    summary = []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        samples = pd.DataFrame(read_json(raw / "samples.json"))
        records = []
        for (scenario, mode), group in samples.groupby(
            ["scenario", "mode"], sort=False
        ):
            good = group[group.status == "ok"]
            records.append(
                {
                    "campaign": cid,
                    "scenario": scenario,
                    "strategy": mode,
                    "samples": len(good),
                    "failures": len(group) - len(good),
                    **state["changes"][scenario],
                    **summarize(good.client_ms.tolist()),
                }
            )
        summary.extend(records)
        frame = pd.DataFrame(records)
        clean = frame[(frame.failures == 0) & (frame.samples > 0)]
        image = None
        if not clean.empty:
            fig, ax = plt.subplots(figsize=(8, 3.6), layout="constrained")
            sns.barplot(
                data=clean,
                x="median",
                y="scenario",
                hue="strategy",
                order=state["settings"]["scenarios"],
                palette={"full": "#264b7c", "incremental": "#247966"},
                ax=ax,
            )
            ax.set(
                title="Median committed load latency", xlabel="Milliseconds", ylabel=""
            )
            sns.despine(ax=ax)
            basename = "latency" if len(ids) == 1 else f"latency-{cid[:8]}"
            for suffix in ("png", "svg"):
                fig.savefig(
                    chart_dir / f"{basename}.{suffix}", dpi=300, bbox_inches="tight"
                )
            plt.close(fig)
            image = chart_dir / f"{basename}.png"
        cfg = state["settings"]
        rows, seed = state["manifest"]["order_items"], state["manifest"]["seed"]
        path = f"datasets/ecommerce-v{state['manifest']['generator_version']}-{rows}-{seed}"
        options = ["--scenarios", ",".join(cfg["scenarios"]), "--order", cfg["order"]]
        for key in ("warmups", "repetitions", "timeout", "order_seed"):
            options += ["--" + key.replace("_", "-"), str(cfg[key])]
        command = shlex.join(
            [
                "uv",
                "run",
                "dpb",
                "benchmark",
                "--suite",
                "full-vs-incremental",
                "--data",
                path,
                *options,
            ]
        )
        reproduce = "\n".join(
            [
                "uv sync --locked",
                "docker compose up -d --wait postgres",
                f"uv run dpb generate --rows {rows} --seed {seed}",
                f"campaign=$({command})",
                'uv run dpb report --campaign "$campaign"',
                "docker compose stop postgres",
            ]
        )
        context = json.dumps(state, indent=2)
        visible = frame.reindex(
            columns=[
                "scenario",
                "strategy",
                "samples",
                "failures",
                "inserts",
                "updates",
                "deletes",
                "snapshot",
                "min",
                "max",
                "mean",
                "median",
                "stdev",
                "p95",
                "p99",
                "p95_flag",
                "p99_flag",
            ]
        )
        markdown += [
            f"## Campaign `{cid}`",
            "### Measured client latency in milliseconds",
            table(visible),
            "### Reproduction",
            "Reuse the dataset if it already exists.",
            f"```bash\n{reproduce}\n```",
            "### Provenance",
            f"```json\n{context}\n```",
        ]
        page += [
            f"<h2>Campaign {cid}</h2><h3>Measured client latency in milliseconds</h3>",
            f"<div>{visible.to_html(index=False, na_rep='—', float_format=lambda value: f'{value:.4g}')}</div>",
            f"<h3>Reproduction</h3><p>Reuse any existing dataset.</p><pre>{html.escape(reproduce)}</pre>",
            f"<details><summary>Provenance</summary><pre>{html.escape(context)}</pre></details>",
        ]
        if image:
            markdown.append(f"![Latency by strategy](../../charts/{slug}/{image.name})")
            encoded = base64.b64encode(image.read_bytes()).decode()
            page.append(
                f'<img alt="Latency by strategy" src="data:image/png;base64,{encoded}">'
            )
    write_json(processed / "summary.json", summary)
    pd.DataFrame(summary).to_csv(processed / "summary.csv", index=False)
    if output is None:
        return chart_dir
    report_dir.mkdir(parents=True, exist_ok=True)
    if output in ("all", "markdown"):
        (report_dir / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("all", "html"):
        (report_dir / "report.html").write_text("\n".join(page) + "</html>\n")
    return report_dir
