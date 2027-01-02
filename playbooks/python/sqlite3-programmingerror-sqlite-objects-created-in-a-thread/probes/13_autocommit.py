#!/usr/bin/env python3
"""Experiment E: one shared flagged connection with isolation_level=None and no lock.

2, 4 and 8 threads each run 300 single-statement INSERTs, with the Python 3.12
default cached_statements=128 and with cached_statements=0: 6 cells x 5 fresh
processes = 30 runs and 42,000 INSERTs.
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "13_autocommit.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402

THREADS = (2, 4, 8)
CACHED = (128, 0)
PER_THREAD = 300
RUNS = 5


def main() -> None:
    order, cells, all_runs = [], {}, []
    for cached in CACHED:
        for threads in THREADS:
            name = f"t{threads}_c{cached}"
            order.append(name)
            runs = [run_driver("autocommit_driver.py", str(threads), str(cached),
                               str(PER_THREAD), timeout=120) for _ in range(RUNS)]
            all_runs.extend(runs)
            errors = [run["errors_total"] for run in runs]
            lost = [run["lost_after_ok"] for run in runs]
            dup = [run["dup_extra"] for run in runs]
            kinds: dict[str, int] = {}
            for run in runs:
                for key, value in run["errors"].items():
                    kinds[key] = kinds.get(key, 0) + value
            keys = [json.dumps({key: run[key] for key in
                                ("ok", "errors_total", "rows", "distinct", "dup_extra",
                                 "lost_after_ok")}, sort_keys=True) for run in runs]
            samples = [run["sample_duplicates"] for run in runs if run["sample_duplicates"]]
            cells[name] = {
                "threads": threads, "cached_statements": cached, "per_thread": PER_THREAD,
                "expected": threads * PER_THREAD, "runs": RUNS,
                "errors_all": errors, "errors_total": sum(errors),
                "errors_min": min(errors), "errors_max": max(errors),
                "errors_median": statistics.median(errors),
                "runs_with_errors": sum(1 for value in errors if value),
                "kinds": kinds,
                "lost_all": lost, "lost_total": sum(lost),
                "runs_with_loss": sum(1 for value in lost if value),
                "dup_all": dup, "dup_total": sum(dup),
                "runs_with_dup": sum(1 for value in dup if value),
                "rows_all": [run["rows"] for run in runs],
                "distinct_all": [run["distinct"] for run in runs],
                "ok_all": [run["ok"] for run in runs],
                "identical_runs": keys.count(keys[0]),
                "sample_duplicates": samples[0] if samples else [],
                "sample_missing": next((run["sample_missing"] for run in runs
                                        if run["sample_missing"]), []),
            }
    default_cells = [cells[name] for name in order if name.endswith("_c128")]
    zero_cells = [cells[name] for name in order if name.endswith("_c0")]
    summary = {
        "cases": len(order), "runs_each": RUNS, "total_runs": len(order) * RUNS,
        "threads": len(THREADS), "cached_settings": len(CACHED), "per_thread": PER_THREAD,
        "total_inserts": sum(run["expected"] for run in all_runs),
        "runs_cached_128": len(default_cells) * RUNS,
        "runs_cached_0": len(zero_cells) * RUNS,
        "errors_cached_128": sum(cell["errors_total"] for cell in default_cells),
        "errors_cached_0": sum(cell["errors_total"] for cell in zero_cells),
        "runs_with_errors_cached_128": sum(cell["runs_with_errors"] for cell in default_cells),
        "runs_with_errors_cached_0": sum(cell["runs_with_errors"] for cell in zero_cells),
        "runs_with_loss_cached_128": sum(cell["runs_with_loss"] for cell in default_cells),
        "runs_with_dup_cached_128": sum(cell["runs_with_dup"] for cell in default_cells),
        "lost_cached_128": sum(cell["lost_total"] for cell in default_cells),
        "dup_cached_128": sum(cell["dup_total"] for cell in default_cells),
        "lost_cached_0": sum(cell["lost_total"] for cell in zero_cells),
        "dup_cached_0": sum(cell["dup_total"] for cell in zero_cells),
        "clean_runs_cached_0": sum(1 for cell in zero_cells
                                   for value, lost, dup in zip(cell["errors_all"],
                                                               cell["lost_all"],
                                                               cell["dup_all"])
                                   if value == 0 and lost == 0 and dup == 0),
    }
    record = {"meta": {"runs_each": RUNS, "per_thread": PER_THREAD},
              "order": order, "cells": cells, "summary": summary, "runs": all_runs}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in order:
        cell = cells[name]
        print(f"{name:10} errors={cell['errors_all']} lost={cell['lost_all']} "
              f"dup={cell['dup_all']} rows={cell['rows_all']} identical={cell['identical_runs']}")


if __name__ == "__main__":
    main()
