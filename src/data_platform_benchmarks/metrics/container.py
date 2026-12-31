import json
import logging
import re
import subprocess
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Event, Thread
from uuid import uuid4

from data_platform_benchmarks.core.model import write_json

LOG = logging.getLogger(__name__)
UNITS = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}


def memory_bytes(value: str) -> int:
    match = re.fullmatch(r"([\d.]+)\s*(B|KiB|MiB|GiB|TiB)", value.strip())
    if not match:
        raise ValueError("Unsupported Docker memory unit")
    return round(float(match[1]) * UNITS[match[2]])


@contextmanager
def container_samples(root: Path, engine_state: dict, interval: int | None):
    managed = {
        value["allocation"]["container"][:12]: engine
        for engine, value in engine_state.items()
        if value["allocation"]
    }
    if interval is None or not managed:
        yield
        return
    stopped = Event()

    def sample() -> None:
        while not stopped.is_set():
            try:
                result = subprocess.run(
                    [
                        "docker",
                        "stats",
                        "--no-stream",
                        "--format",
                        "{{json .}}",
                        *managed,
                    ],
                    capture_output=True,
                    check=True,
                    text=True,
                    timeout=8,
                )
                for line in result.stdout.splitlines():
                    row = json.loads(line)
                    used, _ = row["MemUsage"].split("/", maxsplit=1)
                    engine = managed[row["ID"][:12]]
                    stamp = datetime.now(UTC).isoformat()
                    write_json(
                        root / "container" / f"{uuid4().hex}.json",
                        {
                            "engine": engine,
                            "timestamp": stamp,
                            "docker_cpu_percent": float(
                                row["CPUPerc"].removesuffix("%")
                            ),
                            "docker_memory_bytes": memory_bytes(used),
                        },
                    )
            except (subprocess.SubprocessError, ValueError, OSError, KeyError) as error:
                LOG.warning(
                    "container_sampler_unavailable error_type=%s", type(error).__name__
                )
            stopped.wait(interval)

    thread = Thread(target=sample, name="dpb-container-sampler", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stopped.set()
        thread.join()
