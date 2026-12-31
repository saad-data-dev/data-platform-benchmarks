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

TITLE = "PostgreSQL indexing strategies"
METHOD = (
    "All four tables start from the same order items, ordered by date then item ID, with a B-tree primary key "
    "on item ID. Each candidate adds one secondary index: date B-tree, customer/date B-tree, or date BRIN "
    "with 16 pages per range. The same predicates and writes are used across all layouts. "
    "Read latency includes client query dispatch and fetch. Write latency includes the statement and commit. "
    "Baseline restoration, ANALYZE and exact validation are outside the timer. Reads are checked against "
    "an exact reference digest. Writes are compared with the expected complete target using bidirectional EXCEPT ALL."
)
LIMITS = (
    "This is a warm, single-client PostgreSQL experiment. Parallel gather workers are disabled. "
    "The BRIN candidate benefits from physical date locality when the predicate can prune ranges. "
    "One secondary index build per candidate is measured after data load. Separate EXPLAIN runs "
    "record observed access paths outside the latency measurements. The workload does not measure concurrent writes, "
    "WAL volume, long-term bloat, or maintenance. Quick sample counts limit tail-percentile reliability."
)
PALETTE = {
    "pk_only": "#667085",
    "btree_date": "#27518c",
    "btree_customer_date": "#a65516",
    "brin_date": "#247966",
}
STYLE = (
    "<style>body{max-width:1180px;margin:2rem auto;padding:0 1rem;font:16px system-ui;color:#172c40}"
    "div,pre{overflow:auto}img{max-width:100%}td,th{padding:.35rem;border:1px solid #ddd}"
    "table{border-collapse:collapse}</style>"
)


def indexing_report(ids: list[str], output: str | None) -> Path:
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
        STYLE,
        f"<h1>{TITLE}</h1><h2>Methodology</h2><p>{METHOD}</p><h2>Experimental limits</h2><p>{LIMITS}</p>",
    ]
    summary, build = [], []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        plans = read_json(raw / "plans.json")
        samples = pd.DataFrame(read_json(raw / "samples.json"))
        records = []
        for (name, phase, layout), group in samples.groupby(
            ["scenario", "phase", "layout"], sort=False
        ):
            good = group[group.status == "ok"]
            records.append(
                {
                    "campaign": cid,
                    "scenario": name,
                    "phase": phase,
                    "layout": layout,
                    "samples": len(good),
                    "failures": len(group) - len(good),
                    "rows": state["read_validation"][name]["matched_items"]
                    if phase == "read"
                    else state["expected_write_rows"],
                    "access": "; ".join(plans[name][layout]["access"])
                    if phase == "read"
                    else None,
                    **summarize(good.client_ms.tolist()),
                }
            )
        summary.extend(records)
        frame = pd.DataFrame(records)
        index_rows = [
            {"campaign": cid, "layout": layout, **info}
            for layout, info in state["layouts"].items()
        ]
        build.extend(index_rows)
        metadata = pd.DataFrame(index_rows).drop(columns="campaign")
        markdown.append(f"## Campaign `{cid}`")
        page.append(f"<h2>Campaign {cid}</h2>")
        for label, data in (
            (
                "Client latency in milliseconds and observed access paths",
                frame.drop(columns="campaign"),
            ),
            ("Secondary index build and storage", metadata),
        ):
            markdown.extend([f"### {label}", table(data)])
            page.extend(
                [
                    f"<h3>{label}</h3>",
                    f"<div>{data.to_html(index=False, na_rep='—', float_format=lambda v: f'{v:.4g}')}</div>",
                ]
            )
        for phase in ("read", "write"):
            observed = frame[
                (frame.phase == phase) & (frame.failures == 0) & (frame.samples > 0)
            ]
            if observed.empty:
                continue
            fig, axis = plt.subplots(figsize=(8, 4), layout="constrained")
            sns.barplot(
                data=observed,
                x="median",
                y="scenario",
                hue="layout",
                hue_order=list(PALETTE),
                palette=PALETTE,
                ax=axis,
            )
            axis.set(
                title=f"Median {phase} latency by index layout",
                xlabel="Milliseconds",
                ylabel="",
            )
            sns.despine(ax=axis)
            name = f"{phase}-latency" if len(ids) == 1 else f"{phase}-latency-{cid[:8]}"
            for ext in ("png", "svg"):
                fig.savefig(charts / f"{name}.{ext}", dpi=300, bbox_inches="tight")
            plt.close(fig)
            image = charts / f"{name}.png"
            markdown.append(
                f"![Median {phase} latency](../../charts/{slug}/{image.name})"
            )
            encoded = base64.b64encode(image.read_bytes()).decode()
            page.append(
                f'<img alt="Median {phase} latency" src="data:image/png;base64,{encoded}">'
            )
        cfg, manifest = state["settings"], state["manifest"]
        rows, seed = manifest["order_items"], manifest["seed"]
        path = f"datasets/ecommerce-v{manifest['generator_version']}-{rows}-{seed}"
        options = ["--scenarios", ",".join(cfg["scenarios"]), "--order", cfg["order"]]
        for key in ("warmups", "repetitions", "timeout", "order_seed"):
            options.extend(["--" + key.replace("_", "-"), str(cfg[key])])
        cmd = shlex.join(
            [
                "uv",
                "run",
                "dpb",
                "benchmark",
                "--suite",
                "indexing",
                "--data",
                path,
                *options,
            ]
        )
        commands = "\n".join(
            [
                "uv sync --locked",
                "docker compose up -d --wait postgres",
                f"uv run dpb generate --rows {rows} --seed {seed}",
                f"campaign=$({cmd})",
                'uv run dpb report --campaign "$campaign"',
                "docker compose stop postgres",
            ]
        )
        context = json.dumps(state, indent=2)
        markdown.extend(
            [
                "### Reproduction",
                "Skip dataset generation when reusing a verified dataset.",
                f"```bash\n{commands}\n```",
                "### Provenance",
                f"```json\n{context}\n```",
            ]
        )
        page.extend(
            [
                f"<h3>Reproduction</h3><p>Reuse any existing dataset.</p><pre>{html.escape(commands)}</pre>",
                f"<details><summary>Provenance</summary><pre>{html.escape(context)}</pre></details>",
            ]
        )
    for name, records in (("summary", summary), ("indexes", build)):
        write_json(processed / f"{name}.json", records)
        pd.DataFrame(records).to_csv(processed / f"{name}.csv", index=False)
    if output is None:
        return charts
    report.mkdir(parents=True, exist_ok=True)
    if output in ("all", "markdown"):
        (report / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("all", "html"):
        (report / "report.html").write_text("\n".join(page) + "</html>\n")
    return report
