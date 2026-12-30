#!/usr/bin/env python3
"""LockedDict stress: writer with two locked calls (split) against swap() / mutate() (atomic)."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_locked.json"
DRIVER = ROOT / "sandbox" / "locked_driver.py"
RUNS = 5
MODES = ["split", "atomic", "batch"]
INTERVALS = [0.005, 0.00001]


def run_once(mode: str, interval: float) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    done = subprocess.run([sys.executable, str(DRIVER), mode, repr(interval)],
                          capture_output=True, text=True, timeout=120, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{mode}@{interval}: exit {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cells: dict[str, dict] = {}
    for mode in MODES:
        for interval in INTERVALS:
            runs = [run_once(mode, interval) for _ in range(RUNS)]
            name = f"{mode}@{interval:g}"
            snapshots = [row["snapshots"] for row in runs]
            short = [row["not_2000"] for row in runs]
            cells[name] = {
                "mode": mode, "interval": interval,
                "snapshots": snapshots, "snapshots_min": min(snapshots),
                "snapshots_max": max(snapshots), "snapshots_total": sum(snapshots),
                "len_min": min(row["len_min"] for row in runs),
                "len_max": max(row["len_max"] for row in runs),
                "len_2000_total": sum(row["len_2000"] for row in runs),
                "len_1999_total": sum(row["len_1999"] for row in runs),
                "not_2000": short, "not_2000_min": min(short), "not_2000_max": max(short),
                "not_2000_total": sum(short), "not_2000_runs": sum(1 for value in short if value),
                "writer_steps_total": sum(row["writer_steps"] for row in runs),
                "writer_steps_min": min(row["writer_steps"] for row in runs),
                "writer_steps_max": max(row["writer_steps"] for row in runs),
                "final_len_all": all(row["final_len"] == 2000 for row in runs),
                "error_count": sum(row["error_count"] for row in runs),
            }
    summary = {
        "modes": len(MODES), "intervals": len(INTERVALS), "runs_each": RUNS,
        "total_runs": len(MODES) * len(INTERVALS) * RUNS,
        "keys": 2000, "duration_s": 0.4,
        "split_005_not_2000": cells["split@0.005"]["not_2000_total"],
        "split_1e5_not_2000": cells["split@1e-05"]["not_2000_total"],
        "split_005_runs": cells["split@0.005"]["not_2000_runs"],
        "split_1e5_runs": cells["split@1e-05"]["not_2000_runs"],
        "atomic_not_2000": (cells["atomic@0.005"]["not_2000_total"]
                            + cells["atomic@1e-05"]["not_2000_total"]),
        "batch_not_2000": (cells["batch@0.005"]["not_2000_total"]
                           + cells["batch@1e-05"]["not_2000_total"]),
        "atomic_1e5_snapshots": cells["atomic@1e-05"]["snapshots_total"],
        "batch_1e5_snapshots": cells["batch@1e-05"]["snapshots_total"],
        "split_1e5_snapshots": cells["split@1e-05"]["snapshots_total"],
    }
    record = {
        "meta": {"python": platform.python_version(), "keys": 2000, "duration_s": 0.4,
                 "runs_each": RUNS, "intervals": INTERVALS, "modes": MODES},
        "order": [f"{m}@{i:g}" for m in MODES for i in INTERVALS],
        "cells": cells, "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for name in record["order"]:
        c = cells[name]
        print(f"{name:20} snapshots {c['snapshots_min']:6}-{c['snapshots_max']:6} "
              f"len {c['len_min']}-{c['len_max']} 1999x {c['len_1999_total']:6} "
              f"not2000 {c['not_2000_runs']}/{RUNS} runs (total {c['not_2000_total']}) "
              f"steps {c['writer_steps_min']}-{c['writer_steps_max']}")


if __name__ == "__main__":
    main()
