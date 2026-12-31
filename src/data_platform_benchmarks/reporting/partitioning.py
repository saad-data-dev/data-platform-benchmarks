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

TITLE = "PostgreSQL monthly partitioning"
METHOD = (
    "Both layouts store the same order items enriched with order date. Their rows are inserted in date and item order, "
    "and both use equivalent B-tree primary keys on order day and item ID. One table uses a single heap and the other "
    "uses 24 monthly range partitions. The campaign checks both table copies with bidirectional EXCEPT ALL, "
    "then verifies every query response against its reference digest. Measured client time includes query execution "
    "and fetch. Partition planning, statistics maintenance and storage trade-offs apply to this schema and workload."
)
LIMITS = (
    "The workload uses warm data, one client and disabled parallel gather workers. Pruning is enabled. "
    "Separate EXPLAIN ANALYZE runs record executed relations and PostgreSQL buffer counters; those runs do not "
    "contribute to latency summaries. Read blocks represent shared-buffer misses and may come from the Linux page cache. "
    "Relation size includes indexes and excludes WAL. Quick tail estimates are descriptive. "
    "Larger datasets, different indexes, partition sizes and concurrent writes can change the ranking."
)


def partition_report(ids: list[str], output: str | None) -> Path:
    if len(set(ids)) != len(ids):
        raise ValueError("Campaign IDs must be unique")
    slug = ids[0] if len(ids) == 1 else "comparison-" + "-".join(cid[:8] for cid in ids)
    processed, charts, report = (
        Path("results") / part / slug for part in ("processed", "charts", "reports")
    )
    charts.mkdir(parents=True, exist_ok=True)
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
        "<style>body{max-width:1100px;margin:2rem auto;padding:0 1rem;font:16px system-ui;color:#172c40}"
        "div,pre{overflow:auto}img{max-width:100%}td,th{padding:.35rem;border:1px solid #ddd}"
        "table{border-collapse:collapse}</style>",
        f"<h1>{TITLE}</h1><h2>Methodology</h2><p>{METHOD}</p><h2>Experimental limits</h2><p>{LIMITS}</p>",
    ]
    summary = []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        plans = read_json(raw / "plans.json")
        samples = pd.DataFrame(read_json(raw / "samples.json"))
        records = []
        for (name, layout), group in samples.groupby(
            ["scenario", "layout"], sort=False
        ):
            observed = plans[name][layout]
            good = group[group.status == "ok"]
            records.append(
                {
                    "campaign": cid,
                    "scenario": name,
                    "layout": layout,
                    "successful": len(good),
                    "failures": len(group) - len(good),
                    "matched_items": state["validation"][name]["matched_items"],
                    "relations_scanned": len(observed["relations"]),
                    "partitions_scanned": len(observed["relations"])
                    if layout == "partitioned"
                    else None,
                    "shared_hit_blocks": observed["shared_hit_blocks"],
                    "shared_read_blocks": observed["shared_read_blocks"],
                    **summarize(good.client_ms.tolist()),
                }
            )
        summary.extend(records)
        frame = pd.DataFrame(records)
        clean = frame[(frame.failures == 0) & (frame.successful > 0)]
        storage = pd.DataFrame(
            [
                {"layout": layout, "bytes": size}
                for layout, size in state["storage_bytes"].items()
            ]
        )
        markdown.append(f"## Campaign `{cid}`")
        page.append(f"<h2>Campaign {cid}</h2>")
        for label, data in (
            (
                "Measured latency in milliseconds and observed plan metrics",
                frame.drop(columns="campaign"),
            ),
            ("Relation and index storage", storage),
        ):
            markdown.extend([f"### {label}", table(data)])
            page.extend(
                [
                    f"<h3>{label}</h3>",
                    f"<div>{data.to_html(index=False, na_rep='—', float_format=lambda v: f'{v:.4g}')}</div>",
                ]
            )
        if not clean.empty:
            fig, ax = plt.subplots(figsize=(8, 3.6), layout="constrained")
            sns.barplot(
                data=clean,
                x="median",
                y="scenario",
                hue="layout",
                order=state["settings"]["scenarios"],
                palette={"unpartitioned": "#264b7c", "partitioned": "#247966"},
                ax=ax,
            )
            ax.set(
                title="Median PostgreSQL client latency",
                xlabel="Milliseconds",
                ylabel="",
            )
            sns.despine(ax=ax)
            basename = "latency" if len(ids) == 1 else f"latency-{cid[:8]}"
            for extension in ("png", "svg"):
                fig.savefig(
                    charts / f"{basename}.{extension}", dpi=300, bbox_inches="tight"
                )
            plt.close(fig)
            image = charts / f"{basename}.png"
            markdown.append(
                f"![Median latency by layout](../../charts/{slug}/{image.name})"
            )
            page.append(
                f'<img alt="Median latency by layout" src="data:image/png;base64,{base64.b64encode(image.read_bytes()).decode()}">'
            )
        cfg, manifest = state["settings"], state["manifest"]
        rows, seed = manifest["order_items"], manifest["seed"]
        path = f"datasets/ecommerce-v{manifest['generator_version']}-{rows}-{seed}"
        args = ["--scenarios", ",".join(cfg["scenarios"]), "--order", cfg["order"]]
        for key in ("warmups", "repetitions", "timeout", "order_seed"):
            args.extend(["--" + key.replace("_", "-"), str(cfg[key])])
        command = shlex.join(
            [
                "uv",
                "run",
                "dpb",
                "benchmark",
                "--suite",
                "partitioning",
                "--data",
                path,
                *args,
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
        markdown.extend(
            [
                "### Reproduction",
                "Reuse any generated dataset.",
                f"```bash\n{reproduce}\n```",
                "### Provenance",
                f"```json\n{context}\n```",
            ]
        )
        page.extend(
            [
                f"<h3>Reproduction</h3><p>Reuse any generated dataset.</p><pre>{html.escape(reproduce)}</pre>",
                f"<details><summary>Provenance</summary><pre>{html.escape(context)}</pre></details>",
            ]
        )
    write_json(processed / "summary.json", summary)
    pd.DataFrame(summary).to_csv(processed / "summary.csv", index=False)
    if output is None:
        return charts
    report.mkdir(parents=True, exist_ok=True)
    if output in ("all", "markdown"):
        (report / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("all", "html"):
        (report / "report.html").write_text("\n".join(page) + "</html>\n")
    return report
