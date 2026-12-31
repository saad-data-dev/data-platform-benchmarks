import statistics
from collections.abc import Sequence

import numpy as np


def summarize(values: Sequence[float]) -> dict:
    n = len(values)
    if n == 0:
        return dict.fromkeys(
            ("min", "max", "mean", "median", "stdev", "p50", "p95", "p99")
        )
    p50, p95, p99 = (
        float(item) for item in np.percentile(values, [50, 95, 99], method="linear")
    )
    return {
        "min": min(values),
        "max": max(values),
        "mean": statistics.mean(values),
        "median": statistics.median(values),
        "stdev": statistics.stdev(values) if n > 1 else None,
        "p50": p50,
        "p95": p95,
        "p99": p99,
        "p50_flag": "low sample count" if n < 20 else "descriptive",
        "p95_flag": "sparse tail" if n < 400 else "descriptive",
        "p99_flag": "sparse tail" if n < 2000 else "descriptive",
    }
