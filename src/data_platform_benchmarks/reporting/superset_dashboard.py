import base64
import html
import json
import shlex
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import seaborn as sns

from data_platform_benchmarks.core.model import read_json, write_json
from data_platform_benchmarks.metrics.statistics import summarize
from data_platform_benchmarks.reporting.file_formats import table

TITLE = "Superset dashboard performance"
METHOD = (
    "Chromium navigates to the same authenticated three-chart Superset dashboard in a fresh browser context for "
    "each visit. The benchmark times navigation until all three tables are visible with data. It separately "
    "records each chart API request through response download. Both paths use the same page, authentication state "
    "and PostgreSQL views. The cache-disabled path neither reads nor writes the chart cache, so every chart "
    "queries PostgreSQL. The warm path reads a populated Redis chart cache with a 300-second TTL. Every returned dataset is validated against an exact SQL result digest. "
    "Superset's is_cached flag verifies the cache path for each chart, and Redis keys are checked "
    "before and after the measured visits."
)
LIMITS = (
    "Superset and Chromium run directly on the host without CPU or memory limits, unlike PostgreSQL and Redis. "
    "This is one local browser visiting one dashboard with pre-authenticated sessions and warm infrastructure. "
    "Fresh contexts limit reuse of browser HTTP cache. The measurement includes frontend loading and rendering, "
    "network and Superset request handling. Chart API timings include response transfer and do not measure SQL execution alone. "
    "Chart requests can overlap. Other Superset caches remain configured identically. "
    "The paired Quick sample count supports descriptive medians; tail estimates are sparse."
)


def paired(samples: list[dict]) -> dict:
    """Compare both cache policies within each trial where both visits succeeded."""
    trials: dict[int, dict[str, float]] = {}
    for record in samples:
        if record["status"] == "ok":
            trials.setdefault(record["trial"], {})[record["mode"]] = record[
                "dashboard_ms"
            ]
    pairs = [
        (pair["cache-disabled"], pair["warm-cache"])
        for pair in trials.values()
        if len(pair) == 2
    ]
    if not pairs:
        return {"pairs": 0}
    saved = [disabled - warm for disabled, warm in pairs]
    return {
        "pairs": len(pairs),
        "warm_faster": sum(value > 0 for value in saved),
        "median_saved_ms": median(saved),
        "min_saved_ms": min(saved),
        "max_saved_ms": max(saved),
        "median_saved_pct": median(
            100 * (disabled - warm) / disabled for disabled, warm in pairs
        ),
    }


def superset_report(ids: list[str], output: str | None) -> Path:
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
    dashboards, chart_stats, chart_samples, comparisons = [], [], [], []
    for cid in ids:
        raw = Path("results/raw") / cid
        state = read_json(raw / "campaign.json")
        if not state.get("finished_at"):
            raise ValueError(f"Campaign is incomplete: {cid}")
        if "chart_cache" not in state:
            raise ValueError(
                f"Campaign {cid} predates the write-free cache-disabled policy. Run a new one"
            )
        samples = read_json(raw / "samples.json")
        by_mode = []
        for mode in ("cache-disabled", "warm-cache"):
            records = [record for record in samples if record["mode"] == mode]
            good = [record for record in records if record["status"] == "ok"]
            charts_observed = sum(record.get("chart_requests", 0) for record in records)
            hits = sum(record.get("chart_hits", 0) for record in records)
            by_mode.append(
                {
                    "campaign": cid,
                    "mode": mode,
                    "successful": len(good),
                    "failures": len(records) - len(good),
                    "chart_requests": charts_observed,
                    "cache_hits": hits,
                    "hit_pct": 100 * hits / charts_observed
                    if charts_observed
                    else None,
                    **summarize([record["dashboard_ms"] for record in good]),
                }
            )
            for name in state["expected"]:
                result = [
                    {
                        "campaign": cid,
                        "mode": mode,
                        "chart": name,
                        "trial": record["trial"],
                        **record["charts"][name],
                    }
                    for record in good
                ]
                chart_samples.extend(result)
                chart_stats.append(
                    {
                        "campaign": cid,
                        "mode": mode,
                        "chart": name,
                        "n": len(result),
                        **summarize([row["api_ms"] for row in result]),
                    }
                )
        dashboards.extend(by_mode)
        comparison = {"campaign": cid, **paired(samples)}
        comparisons.append(comparison)
        frame = pd.DataFrame(by_mode)
        chart_frame = pd.DataFrame(
            [row for row in chart_stats if row["campaign"] == cid]
        )
        markdown.append(f"## Campaign `{cid}`")
        page.append(f"<h2>Campaign {cid}</h2>")
        for label, data in (
            (
                "Dashboard client latency in milliseconds",
                frame.drop(columns="campaign"),
            ),
            (
                "Paired comparison, cache-disabled minus warm-cache",
                pd.DataFrame([comparison]).drop(columns="campaign"),
            ),
            (
                "Chart HTTP latency in milliseconds",
                chart_frame.drop(columns="campaign"),
            ),
        ):
            markdown.extend([f"### {label}", table(data)])
            page.extend(
                [
                    f"<h3>{label}</h3>",
                    f"<div>{data.to_html(index=False, na_rep='—', float_format=lambda v: f'{v:.4g}')}</div>",
                ]
            )
        fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
        hue = {"cache-disabled": "#526678", "warm-cache": "#247966"}
        clean = frame[frame.failures == 0].dropna(subset=["median"])
        clean_charts = chart_frame.dropna(subset=["median"])
        if not clean.empty:
            sns.barplot(
                data=clean,
                x="median",
                y="mode",
                hue="mode",
                legend=False,
                palette=hue,
                ax=axes[0],
            )
        if not clean_charts.empty:
            sns.barplot(
                data=clean_charts,
                x="median",
                y="chart",
                hue="mode",
                palette=hue,
                ax=axes[1],
            )
            sns.move_legend(
                axes[1], "upper left", bbox_to_anchor=(1, 1), title=None, frameon=False
            )
        axes[0].set(title="Dashboard visible", xlabel="Median ms", ylabel="")
        axes[1].set(title="Chart API", xlabel="Median ms", ylabel="")
        sns.despine(fig=fig)
        name = "dashboard-latency" if len(ids) == 1 else f"dashboard-latency-{cid[:8]}"
        for ext in ("png", "svg"):
            fig.savefig(charts / f"{name}.{ext}", dpi=300, bbox_inches="tight")
        plt.close(fig)
        image = charts / f"{name}.png"
        markdown.append(
            f"![Dashboard and chart API latency](../../charts/{slug}/{image.name})"
        )
        page.append(
            f'<img alt="Dashboard and chart API latency" src="data:image/png;base64,{base64.b64encode(image.read_bytes()).decode()}">'
        )
        cfg, data = state["settings"], state["manifest"]
        rows, seed = data["order_items"], data["seed"]
        path = f"datasets/ecommerce-v{data['generator_version']}-{rows}-{seed}"
        flags = ["--order", cfg["order"]]
        for key in ("warmups", "repetitions", "timeout", "order_seed"):
            flags.extend(["--" + key.replace("_", "-"), str(cfg[key])])
        command = shlex.join(
            [
                "uv",
                "run",
                "--extra",
                "superset",
                "dpb",
                "benchmark",
                "--suite",
                "superset-performance",
                "--data",
                path,
                *flags,
            ]
        )
        reproduce = "\n".join(
            [
                "make superset-sync",
                "make cache-start",
                f"uv run dpb generate --rows {rows} --seed {seed}",
                f"campaign=$({command})",
                'uv run dpb report --campaign "$campaign"',
                "make cache-stop",
            ]
        )
        context = json.dumps(state, indent=2)
        markdown.extend(
            [
                "### Reproduction",
                "Reuse an existing dataset when available.",
                f"```bash\n{reproduce}\n```",
                "### Provenance",
                f"```json\n{context}\n```",
            ]
        )
        page.extend(
            [
                f"<h3>Reproduction</h3><p>Reuse an existing dataset when available.</p><pre>{html.escape(reproduce)}</pre>",
                f"<details><summary>Provenance</summary><pre>{html.escape(context)}</pre></details>",
            ]
        )
    for name, rows in (
        ("summary", dashboards),
        ("paired-comparison", comparisons),
        ("chart-summary", chart_stats),
        ("chart-samples", chart_samples),
    ):
        write_json(processed / f"{name}.json", rows)
        pd.DataFrame(rows).to_csv(processed / f"{name}.csv", index=False)
    if output is None:
        return charts
    report.mkdir(parents=True, exist_ok=True)
    if output in ("all", "markdown"):
        (report / "report.md").write_text("\n\n".join(markdown) + "\n")
    if output in ("all", "html"):
        (report / "report.html").write_text("\n".join(page) + "</html>\n")
    return report
