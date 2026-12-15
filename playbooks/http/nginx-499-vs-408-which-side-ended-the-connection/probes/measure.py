"""Small pieces every probe shares: where the records go, and how a repeated number is kept."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"


def write(name: str, data: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.name}")


def span(values, places: int = 1) -> dict:
    """A median with the range of the runs beside it."""
    numbers = [float(value) for value in values]
    return {"median": round(statistics.median(numbers), places),
            "min": round(min(numbers), places), "max": round(max(numbers), places),
            "runs": len(numbers)}


def percentile(values, fraction: float) -> float:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return round(ordered[index], 2)


def host_facts() -> dict:
    return {"kernel": platform.release(), "python": platform.python_version(),
            "libc": " ".join(platform.libc_ver()).strip(), "machine": platform.machine(),
            "cpus": os.cpu_count()}
