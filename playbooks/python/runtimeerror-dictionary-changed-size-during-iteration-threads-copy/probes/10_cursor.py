#!/usr/bin/env python3
"""Where a for loop stops when it ends without an error: the cursor against dk_nentries."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "10_cursor.json"
DRIVER = ROOT / "sandbox" / "cursor_driver.py"
RUNS = 5
INTERVALS = [0.00001, 0.005]


def run_once(interval: float) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    done = subprocess.run([sys.executable, str(DRIVER), repr(interval)],
                          capture_output=True, text=True, timeout=120, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"cursor@{interval}: exit {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cells: dict[str, dict] = {}
    for interval in INTERVALS:
        runs = [run_once(interval) for _ in range(RUNS)]
        name = f"{interval:g}"
        kinds = {}
        small_kinds = {}
        messages: dict[str, int] = {}
        for row in runs:
            for key, value in row["kinds"].items():
                kinds[key] = kinds.get(key, 0) + value
            for key, value in row["small_kinds"].items():
                small_kinds[key] = small_kinds.get(key, 0) + value
            for key, value in row["messages"].items():
                messages[key] = messages.get(key, 0) + value
        small = [row for run in runs for row in run["examples"]]
        cells[name] = {
            "interval": interval,
            "returns_total": sum(row["returns"] for row in runs),
            "returns_min": min(row["returns"] for row in runs),
            "returns_max": max(row["returns"] for row in runs),
            "failures_total": sum(row["failures"] for row in runs),
            "messages": messages,
            "min_count": min(row["min_count"] for row in runs
                             if row["min_count"] is not None) if any(
                row["min_count"] is not None for row in runs) else None,
            "zero_count": sum(row["zero_count"] for row in runs),
            "small_returns_le_10": sum(row["small_returns_le_10"] for row in runs),
            "kinds": kinds, "small_kinds": small_kinds,
            "cursor_min": min(row["cursor_min"] for row in runs),
            "cursor_max": max(row["cursor_max"] for row in runs),
            "nentries_min": min(row["nentries_min"] for row in runs),
            "nentries_max": max(row["nentries_max"] for row in runs),
            "examples": small[:12],
        }
    tiny = cells["1e-05"]
    summary = {
        "runs_each": RUNS, "intervals": INTERVALS, "total_runs": len(INTERVALS) * RUNS,
        "keys": 2000, "duration_s": 0.4,
        "tiny_returns": tiny["returns_total"], "tiny_failures": tiny["failures_total"],
        "tiny_min_count": tiny["min_count"], "tiny_zero_count": tiny["zero_count"],
        "tiny_small_returns": tiny["small_returns_le_10"],
        "tiny_past_the_end": tiny["kinds"].get("past_the_end", 0),
        "tiny_small_past_the_end": tiny["small_kinds"].get("past_the_end", 0),
        "tiny_cursor_min": tiny["cursor_min"], "tiny_cursor_max": tiny["cursor_max"],
        "tiny_nentries_min": tiny["nentries_min"], "tiny_nentries_max": tiny["nentries_max"],
        "default_min_count": cells["0.005"]["min_count"],
        "default_small_returns": cells["0.005"]["small_returns_le_10"],
    }
    record = {"meta": {"python": platform.python_version(), "keys": 2000, "duration_s": 0.4,
                       "runs_each": RUNS, "intervals": INTERVALS},
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    print("tiny kinds:", tiny["kinds"], "small kinds:", tiny["small_kinds"])
    for row in tiny["examples"][:6]:
        print("  ", row)


if __name__ == "__main__":
    main()
