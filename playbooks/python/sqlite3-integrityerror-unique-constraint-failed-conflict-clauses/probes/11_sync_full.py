#!/usr/bin/env python3
"""Cost with the default PRAGMA synchronous = FULL: five write shapes at 10,000 rows, one transaction."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "11_sync_full.json"
DRIVER = ROOT / "sandbox" / "cost_driver.py"
METHODS = ["try_error", "select_insert", "or_ignore", "upsert", "or_replace"]
SIZE = 10000
RUNS = 5
SYNC = "FULL"


def main() -> None:
    rows: dict[str, dict] = {}
    for method in METHODS:
        done = subprocess.run([sys.executable, str(DRIVER), method, str(SIZE), SYNC],
                              capture_output=True, text=True, timeout=180,
                              env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
        if done.returncode != 0:
            raise SystemExit(f"{method}@{SIZE}: {done.stderr[-300:]}")
        record = json.loads(done.stdout.strip().splitlines()[-1])
        timings = [run["ms"] for run in record["runs"]]
        rows[method] = {
            "median_ms": round(statistics.median(timings), 3),
            "min_ms": round(min(timings), 3),
            "max_ms": round(max(timings), 3),
            "runs_ms": timings,
            "rows": record["runs"][0]["rows"],
        }
        print(f"{SIZE:>7} {method:14} {SYNC} median {rows[method]['median_ms']:>9.3f} "
              f"({min(timings):.3f} to {max(timings):.3f}) rows={record['runs'][0]['rows']}")
    order = sorted(METHODS, key=lambda name: rows[name]["median_ms"])
    summary = {"methods": len(METHODS), "reps": RUNS, "size": SIZE, "sync": SYNC,
               "rows_each": rows["upsert"]["rows"], "order": order}
    record = {"meta": {"methods": METHODS, "size": SIZE, "reps": RUNS, "sync": SYNC,
                       "duplicate_every": 10},
              "rows": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
