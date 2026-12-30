#!/usr/bin/env python3
"""Experiment B: six reader methods against one writer thread, two switch intervals, five reps."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_threads.json"
DRIVER = ROOT / "sandbox" / "threads_driver.py"
RUNS = 5
METHODS = ["for_loop", "list", "copy", "sorted", "json_dumps", "json_dumps_indent1"]
INTERVALS = [0.005, 0.00001]


def run_once(method: str, interval: float) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    done = subprocess.run([sys.executable, str(DRIVER), method, repr(interval)],
                          capture_output=True, text=True, timeout=120, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{method}@{interval}: exit {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cells: dict[str, dict] = {}
    for method in METHODS:
        for interval in INTERVALS:
            runs = [run_once(method, interval) for _ in range(RUNS)]
            name = f"{method}@{interval:g}"
            attempts = [row["attempts"] for row in runs]
            failures = [row["failures"] for row in runs]
            messages: dict[str, int] = {}
            for row in runs:
                for label, count in row["messages"].items():
                    messages[label] = messages.get(label, 0) + count
            cells[name] = {
                "method": method, "interval": interval,
                "attempts": attempts, "failures": failures,
                "attempts_min": min(attempts), "attempts_max": max(attempts),
                "failures_min": min(failures), "failures_max": max(failures),
                "failures_total": sum(failures),
                "attempts_total": sum(attempts),
                "messages": messages,
                "size_min": min(row["size_min"] for row in runs if row["size_min"] is not None),
                "size_max": max(row["size_max"] for row in runs if row["size_max"] is not None),
                "short_total": sum(row["short"] for row in runs),
                "json_valid": sum(row["json_valid"] for row in runs),
                "json_invalid": sum(row["json_invalid"] for row in runs),
                "json_keys_min": min((row["json_keys_min"] for row in runs
                                      if row["json_keys_min"] is not None), default=None),
                "json_keys_max": max((row["json_keys_max"] for row in runs
                                      if row["json_keys_max"] is not None), default=None),
                "final_len": runs[0]["final_len"],
            }
    summary = {
        "methods": len(METHODS), "intervals": len(INTERVALS), "runs_each": RUNS,
        "total_runs": len(METHODS) * len(INTERVALS) * RUNS,
        "for_005_fail": cells["for_loop@0.005"]["failures_total"],
        "for_1e5_fail": cells["for_loop@1e-05"]["failures_total"],
        "indent_005_fail": cells["json_dumps_indent1@0.005"]["failures_total"],
        "indent_1e5_fail": cells["json_dumps_indent1@1e-05"]["failures_total"],
        "cjson_total_fail": (cells["json_dumps@0.005"]["failures_total"]
                             + cells["json_dumps@1e-05"]["failures_total"]),
        "cjson_total_attempts": (cells["json_dumps@0.005"]["attempts_total"]
                                 + cells["json_dumps@1e-05"]["attempts_total"]),
        "cjson_invalid": (cells["json_dumps@0.005"]["json_invalid"]
                          + cells["json_dumps@1e-05"]["json_invalid"]),
        "list_1e5_fail": cells["list@1e-05"]["failures_total"],
        "list_1e5_short": cells["list@1e-05"]["short_total"],
        "copy_1e5_short": cells["copy@1e-05"]["short_total"],
        "sorted_1e5_short": cells["sorted@1e-05"]["short_total"],
        "list_005_short": cells["list@0.005"]["short_total"],
        "copy_005_short": cells["copy@0.005"]["short_total"],
        "sorted_005_short": cells["sorted@0.005"]["short_total"],
        "no_failure_methods": sorted(
            {cell["method"] for cell in cells.values() if cell["failures_total"] == 0}),
    }
    record = {
        "meta": {"python": platform.python_version(), "keys": 2000, "duration_s": 0.4,
                 "runs_each": RUNS, "intervals": INTERVALS, "methods": METHODS},
        "order": [f"{m}@{i:g}" for m in METHODS for i in INTERVALS],
        "cells": cells, "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for name in record["order"]:
        c = cells[name]
        print(f"{name:28} attempts {c['attempts_min']:6}-{c['attempts_max']:6} "
              f"failures {c['failures_min']:5}-{c['failures_max']:5} "
              f"(total {c['failures_total']:6}) short {c['short_total']:6} "
              f"json ok/bad {c['json_valid']}/{c['json_invalid']} "
              f"size {c['size_min']}-{c['size_max']}")


if __name__ == "__main__":
    main()
