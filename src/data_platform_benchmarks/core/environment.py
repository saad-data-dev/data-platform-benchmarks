import os
import platform
import re
import shutil
import subprocess
from importlib.metadata import version
from pathlib import Path


def docker(*args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", *args], check=True, text=True, capture_output=capture, timeout=240
    )
    return result.stdout or ""


def resources(engine: str) -> dict | None:
    if not shutil.which("docker"):
        return None
    try:
        container = docker("compose", "ps", "-q", engine, capture=True).strip()
        if not container:
            return None
        import json

        details = json.loads(docker("inspect", container, capture=True))[0]
        bindings = details["NetworkSettings"]["Ports"]
        port = "5432/tcp" if engine == "postgres" else "8123/tcp"
        expected = os.getenv(
            f"DPB_{engine.upper()}_PORT", "15432" if engine == "postgres" else "18123"
        )
        if not any(
            entry["HostPort"] == expected and entry["HostIp"] == "127.0.0.1"
            for entry in bindings.get(port) or []
        ):
            return None
        config = details["HostConfig"]
        return {
            "container": container,
            "image_id": details["Image"],
            "cpus": config["NanoCpus"] / 1e9,
            "memory_bytes": config["Memory"],
            "cpuset": config["CpusetCpus"],
            "memory_swap_bytes": config["MemorySwap"],
        }
    except (subprocess.SubprocessError, OSError, KeyError, ValueError):
        return None


def host() -> dict:
    meminfo = Path("/proc/meminfo").read_text()
    memory = {
        key: int(value) * 1024
        for key, value in re.findall(
            r"^(MemTotal|MemAvailable):\s+(\d+)", meminfo, re.M
        )
    }
    cpuinfo = Path("/proc/cpuinfo").read_text()
    model = re.search(r"^model name\s*:\s*(.+)", cpuinfo, re.M)
    return {
        "os": platform.platform(),
        "python": platform.python_version(),
        "cpu_model": model.group(1) if model else platform.machine(),
        "logical_cpus_available": len(os.sched_getaffinity(0)),
        **memory,
        "disk_total_bytes": shutil.disk_usage(".").total,
        "disk_free_bytes": shutil.disk_usage(".").free,
        "packages": {
            name: version(name)
            for name in (
                "data-platform-benchmarks",
                "numpy",
                "pandas",
                "polars",
                "pyarrow",
                "psycopg",
                "sqlalchemy",
                "clickhouse-connect",
                "matplotlib",
                "seaborn",
            )
        },
    }


def capacity(rows: int, explicit: bool, destination: Path = Path(".")) -> None:
    if rows < 10_000_000:
        return
    if not explicit:
        raise ValueError("Large datasets require --allow-large")
    required_disk = rows * 600 + 2 * 1024**3
    if shutil.disk_usage(destination).free < required_disk:
        raise ValueError(f"Capacity check requires at least {required_disk} free bytes")
    hardware = host()
    if hardware["MemAvailable"] < 4 * 1024**3 or hardware["logical_cpus_available"] < 4:
        raise ValueError(
            "Capacity check requires 4 GiB available RAM and 4 logical CPUs"
        )
