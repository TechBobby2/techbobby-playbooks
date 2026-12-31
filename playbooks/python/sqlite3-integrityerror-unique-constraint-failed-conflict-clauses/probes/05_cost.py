#!/usr/bin/env python3
"""Experiment D: five write shapes over 1,000 / 10,000 / 100,000 rows (1 in 10 present)."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "05_cost.json"
DRIVER = ROOT / "sandbox" / "cost_driver.py"
METHODS = ["try_error", "select_insert", "or_ignore", "upsert", "or_replace"]
SIZES = [1000, 10000, 100000]
RUNS = 5


def main() -> None:
    rows: dict[str, dict] = {}
    for size in SIZES:
        rows[str(size)] = {}
        for method in METHODS:
            done = subprocess.run([sys.executable, str(DRIVER), method, str(size)],
                                  capture_output=True, text=True, timeout=180,
                                  env={"PATH": "/usr/bin:/bin",
                                       "PYTHONDONTWRITEBYTECODE": "1"})
            if done.returncode != 0:
                raise SystemExit(f"{method}@{size}: {done.stderr[-300:]}")
            record = json.loads(done.stdout.strip().splitlines()[-1])
            values = [run["ms"] for run in record["runs"]]
            rows[str(size)][method] = {
                "median_ms": round(statistics.median(values), 3),
                "min_ms": round(min(values), 3),
                "max_ms": round(max(values), 3),
                "runs_ms": values,
                "rows": record["runs"][0]["rows"],
            }
            print(f"{size:>7} {method:14} median {rows[str(size)][method]['median_ms']:>9.3f} "
                  f"({min(values):.3f} to {max(values):.3f}) rows={record['runs'][0]['rows']}")
    summary = {
        "methods": len(METHODS), "sizes": len(SIZES), "reps": RUNS,
        "total_cells": len(METHODS) * len(SIZES),
        "rows_each": rows["100000"]["upsert"]["rows"],
    }
    record = {"meta": {"methods": METHODS, "sizes": SIZES, "reps": RUNS,
                       "duplicate_every": 10},
              "rows": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
