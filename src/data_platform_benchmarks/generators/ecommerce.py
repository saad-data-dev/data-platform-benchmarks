import csv
import shutil
import tempfile
from pathlib import Path

import numpy as np

from data_platform_benchmarks.core.model import TABLES, sha256, write_json

CHUNK = 65_536
VERSION = 1
VOLUMES = (10_000, 100_000, 1_000_000, 10_000_000, 100_000_000)
PRICES = np.asarray([999, 2499, 4999, 8999, 14999, 24999])


def item_values(ids: np.ndarray, products: int, seed: int) -> tuple[np.ndarray, ...]:
    # Stable random access lets every payment sum its line items without a lookup table.
    mixed = ids.astype(np.uint64) + np.uint64(seed)
    mixed = (mixed ^ (mixed >> 30)) * np.uint64(0xBF58476D1CE4E5B9)
    mixed = (mixed ^ (mixed >> 27)) * np.uint64(0x94D049BB133111EB)
    mixed ^= mixed >> 31
    uniform = (mixed >> 11).astype(np.float64) / 2**53
    product = 1 + (uniform**3 * products).astype(np.int64)
    quantity = (
        1 + (mixed % 11 == 0).astype(np.int64) + (mixed % 37 == 0).astype(np.int64)
    )
    return product, quantity, quantity * PRICES[(product - 1) % len(PRICES)]


def dates(rng: np.random.Generator, size: int) -> np.ndarray:
    # Weekend, holiday and year-over-year patterns across two fixed calendar years.
    days = np.arange(731)
    weights = (1 + days / 731) * np.where(days % 7 >= 5, 1.45, 1.0)
    weights *= np.where(np.isin(days // 30, [10, 11, 22, 23]), 2.1, 1.0)
    picked = rng.choice(days, size, p=weights / weights.sum())
    return (np.datetime64("2023-01-01") + picked).astype(str)


def generate(root: Path, rows: int, seed: int) -> Path:
    if rows < 1 or rows > VOLUMES[-1] or not 0 <= seed < 2**63:
        raise ValueError(
            "Expected 1–100,000,000 order items and a nonnegative 63-bit seed"
        )
    dataset = root / f"ecommerce-v{VERSION}-{rows}-{seed}"
    if dataset.exists():
        raise ValueError(
            f"Dataset already exists at {dataset}. Pass this directory to load."
        )
    root.mkdir(parents=True, exist_ok=True)
    orders = (rows + 1) // 2
    customers = max(1, rows // 8)
    products = max(1, rows // 100)
    counts = dict(
        zip(TABLES, [customers, products, orders, rows, orders, rows], strict=True)
    )
    with tempfile.TemporaryDirectory(dir=root) as staging:
        directory = Path(staging) / dataset.name
        directory.mkdir()
        for index, (table, count) in enumerate(counts.items()):
            rng = np.random.default_rng(np.random.SeedSequence([seed, index]))
            with (directory / f"{table}.csv").open("w", newline="") as handle:
                writer = csv.writer(handle, lineterminator="\n")
                for start in range(1, count + 1, CHUNK):
                    ids = np.arange(start, min(start + CHUNK, count + 1))
                    n = len(ids)
                    if table == "customers":
                        values = (
                            rng.choice(["eu", "na", "apac"], n, p=[0.5, 0.35, 0.15]),
                            rng.choice(
                                ["regular", "loyal", "new"], n, p=[0.55, 0.15, 0.30]
                            ),
                        )
                    elif table == "products":
                        values = (
                            np.asarray(
                                ["books", "home", "sports", "beauty", "tech", "premium"]
                            )[(ids - 1) % 6],
                            PRICES[(ids - 1) % 6],
                        )
                    elif table == "orders":
                        values = (
                            1 + (rng.random(n) ** 3 * customers).astype(int),
                            dates(rng, n),
                            rng.choice(["web", "app", "store"], n, p=[0.5, 0.4, 0.1]),
                        )
                    elif table == "order_items":
                        values = ((ids + 1) // 2, *item_values(ids, products, seed))
                    elif table == "payments":
                        first, second = ids * 2 - 1, ids * 2
                        total = item_values(first, products, seed)[2]
                        total += (second <= rows) * item_values(second, products, seed)[
                            2
                        ]
                        values = (
                            ids,
                            total,
                            rng.choice(
                                ["card", "wallet", "transfer"], n, p=[0.7, 0.25, 0.05]
                            ),
                        )
                    else:
                        values = (
                            1 + (rng.random(n) ** 3 * customers).astype(int),
                            dates(rng, n),
                            rng.choice(
                                ["view", "cart", "purchase"], n, p=[0.85, 0.12, 0.03]
                            ),
                        )
                    writer.writerows(zip(ids, *values, strict=True))
        files = {}
        for table, count in counts.items():
            path = directory / f"{table}.csv"
            files[table] = {
                "rows": count,
                "bytes": path.stat().st_size,
                "sha256": sha256(path),
            }
        write_json(
            directory / "manifest.json",
            {
                "dataset": "ecommerce",
                "generator_version": VERSION,
                "seed": seed,
                "order_items": rows,
                "tables": files,
            },
        )
        shutil.move(directory, dataset)
    return dataset
