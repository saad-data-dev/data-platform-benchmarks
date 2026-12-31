import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

TABLES = {
    "customers": ("customer_id", "region", "segment"),
    "products": ("product_id", "category", "price_cents"),
    "orders": ("order_id", "customer_id", "order_day", "channel"),
    "order_items": ("item_id", "order_id", "product_id", "quantity", "revenue_cents"),
    "payments": ("payment_id", "order_id", "amount_cents", "method"),
    "events": ("event_id", "customer_id", "event_day", "event_type"),
}
TEXT = {"region", "segment", "category", "channel", "method", "event_type"}
DATES = {"order_day", "event_day"}
PARENT_KEYS = {
    "orders": {"customer_id": "customers"},
    "order_items": {"order_id": "orders", "product_id": "products"},
    "payments": {"order_id": "orders"},
    "events": {"customer_id": "customers"},
}
ENGINES = ("postgres", "clickhouse")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text())


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            json.dump(value, handle, indent=2, allow_nan=False)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
