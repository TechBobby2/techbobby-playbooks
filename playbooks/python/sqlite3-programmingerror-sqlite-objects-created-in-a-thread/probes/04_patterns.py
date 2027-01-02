#!/usr/bin/env python3
"""Experiment C: seven FastAPI layouts under a real uvicorn server.

Five runs per layout, except the unlocked shared connection (shared_flag), which runs
twenty times so that its 500 count and error-type mix have a distribution rather than a
range across five runs.
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_patterns.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402
from app_lab import CONCURRENT, CLIENTS, LAYOUTS, SEQUENTIAL  # noqa: E402

RUNS_EACH = 5
RUNS = {layout: (20 if layout == "shared_flag" else RUNS_EACH) for layout in LAYOUTS}


def main() -> None:
    cells = {}
    all_runs = []
    for layout in LAYOUTS:
        count = RUNS[layout]
        runs = [run_driver("app_lab.py", layout, timeout=120) for _ in range(count)]
        all_runs.extend(runs)
        keys = [json.dumps({key: run[key] for key in
                            ("sequential", "concurrent_200", "concurrent_500", "errors",
                             "rows", "same_thread_in_dependency")},
                           sort_keys=True) for run in runs]
        failures = [run["concurrent_500"] for run in runs]
        successes = [run["concurrent_200"] for run in runs]
        first = dict(runs[0])
        first["runs"] = count
        first["failures_all"] = failures
        first["successes_all"] = successes
        first["failures_median"] = statistics.median(failures)
        first["failures_min"] = min(failures)
        first["failures_max"] = max(failures)
        first["successes_median"] = statistics.median(successes)
        first["successes_min"] = min(successes)
        first["successes_max"] = max(successes)
        first["identical_runs"] = keys.count(keys[0])
        first["rows_all"] = [run["rows"] for run in runs]
        first["worker_threads_all"] = [run["worker_threads"] for run in runs]
        first["connections_all"] = [run["connections"] for run in runs]
        first["dependency_threads_all"] = [run["dependency_threads"] for run in runs]
        first["same_thread_all"] = [run["same_thread_in_dependency"] for run in runs]
        first["connection_on_handler_thread_all"] = [run["connection_on_handler_thread"]
                                                     for run in runs]
        cells[layout] = first
    error_kinds = sorted({key for run in all_runs for key in run["errors"]})
    shared = cells["shared_flag"]
    summary = {
        "layouts": len(LAYOUTS), "runs_each": RUNS_EACH, "runs_shared_flag": RUNS["shared_flag"],
        "total_runs": sum(RUNS.values()),
        "sequential": SEQUENTIAL, "concurrent": CONCURRENT, "clients": CLIENTS,
        "requests_per_run": SEQUENTIAL + CONCURRENT,
        "total_requests": sum(RUNS.values()) * (SEQUENTIAL + CONCURRENT),
        "layouts_clean": sum(1 for layout in LAYOUTS
                             if all(row["concurrent_500"] == 0 and row["concurrent_200"] == CONCURRENT
                                    and row["rows"] == SEQUENTIAL + CONCURRENT for row in all_runs
                                    if row["layout"] == layout)),
        "unique_error_kinds": len(error_kinds),
        "shared_runs_with_failure": sum(1 for value in shared["failures_all"] if value > 0),
        "shared_runs_zero_failure": sum(1 for value in shared["failures_all"] if value == 0),
    }
    record = {"meta": {"runs_each": RUNS_EACH, "runs": RUNS}, "order": LAYOUTS, "cells": cells,
              "summary": summary, "error_kinds": error_kinds, "runs": all_runs}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for layout in LAYOUTS:
        cell = cells[layout]
        print(f"{layout:12} runs={cell['runs']} seq={cell['sequential']} "
              f"200={cell['concurrent_200']} 500s={cell['failures_all']} rows={set(cell['rows_all'])} "
              f"threads={cell['worker_threads_all']} identical={cell['identical_runs']}/{cell['runs']} "
              f"errors={cell['errors']}")


if __name__ == "__main__":
    main()
