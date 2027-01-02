#!/usr/bin/env python3
"""Experiment D: what each connection layout costs per call (6 layouts x 5 reps x 1000 calls)."""
from __future__ import annotations

import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "05_cost.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402
from cost_driver import CALLS, LAYOUTS  # noqa: E402

REPS = 5


def main() -> None:
    rows = {}
    for layout in LAYOUTS:
        runs = [run_driver("cost_driver.py", layout, timeout=180) for _ in range(REPS)]
        per_call = [run["ms_per_call"] for run in runs]
        first = runs[0]
        rows[layout] = {
            "calls": first["calls"], "threads": first["threads"],
            "connections": first["connections"],
            "rows_all": [run["rows"] for run in runs],
            "ms_per_call_all": per_call,
            "median_ms": round(statistics.median(per_call), 4),
            "min_ms": round(min(per_call), 4), "max_ms": round(max(per_call), 4),
        }
    summary = {
        "layouts": len(LAYOUTS), "reps": REPS, "calls": CALLS,
        "total_calls": len(LAYOUTS) * REPS * CALLS,
    }
    record = {"meta": {"reps": REPS, "calls": CALLS}, "order": LAYOUTS, "rows": rows,
              "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for layout in LAYOUTS:
        row = rows[layout]
        print(f"{layout:22} median {row['median_ms']:.4f} ms/call "
              f"({row['min_ms']:.4f}-{row['max_ms']:.4f}) threads={row['threads']} "
              f"conns={row['connections']} rows={set(row['rows_all'])}")


if __name__ == "__main__":
    main()
