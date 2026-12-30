#!/usr/bin/env python3
"""json.dumps(d, default=...) against the writer thread: the C encoder calls back into Python."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_default.json"
DRIVER = ROOT / "sandbox" / "threads_driver.py"
RUNS = 5
METHOD = "json_dumps_default"
INTERVALS = [0.005, 0.00001]


def run_once(interval: float) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    done = subprocess.run([sys.executable, str(DRIVER), METHOD, repr(interval)],
                          capture_output=True, text=True, timeout=120, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{METHOD}@{interval}: exit {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cells: dict[str, dict] = {}
    for interval in INTERVALS:
        runs = [run_once(interval) for _ in range(RUNS)]
        name = f"{METHOD}@{interval:g}"
        attempts = [row["attempts"] for row in runs]
        failures = [row["failures"] for row in runs]
        messages: dict[str, int] = {}
        for row in runs:
            for label, count in row["messages"].items():
                messages[label] = messages.get(label, 0) + count
        sizes = [row["size_min"] for row in runs if row["size_min"] is not None]
        cells[name] = {
            "method": METHOD, "interval": interval,
            "attempts": attempts, "failures": failures,
            "attempts_min": min(attempts), "attempts_max": max(attempts),
            "failures_min": min(failures), "failures_max": max(failures),
            "failures_total": sum(failures), "attempts_total": sum(attempts),
            "messages": messages,
            "size_min": min(sizes), "size_max": max(row["size_max"] for row in runs),
            "short_total": sum(row["short"] for row in runs),
            "json_valid": sum(row["json_valid"] for row in runs),
            "json_invalid": sum(row["json_invalid"] for row in runs),
            "json_keys_min": min(row["json_keys_min"] for row in runs
                                 if row["json_keys_min"] is not None),
            "json_keys_max": max(row["json_keys_max"] for row in runs
                                 if row["json_keys_max"] is not None),
            "final_len": runs[0]["final_len"],
        }
    tiny = cells[f"{METHOD}@1e-05"]
    summary = {
        "method": METHOD, "runs_each": RUNS, "intervals": len(INTERVALS),
        "total_runs": len(INTERVALS) * RUNS,
        "failures_total": tiny["failures_total"],
        "attempts_total": tiny["attempts_total"],
        "failures_005": cells[f"{METHOD}@0.005"]["failures_total"],
        "attempts_005": cells[f"{METHOD}@0.005"]["attempts_total"],
        "failures_1e5": tiny["failures_total"],
        "attempts_1e5": tiny["attempts_total"],
        "keys_min_1e5": tiny["json_keys_min"], "keys_max_1e5": tiny["json_keys_max"],
        "keys_min_005": cells[f"{METHOD}@0.005"]["json_keys_min"],
        "keys_max_005": cells[f"{METHOD}@0.005"]["json_keys_max"],
        "invalid_json": (tiny["json_invalid"] + cells[f"{METHOD}@0.005"]["json_invalid"]),
        "valid_json": (tiny["json_valid"] + cells[f"{METHOD}@0.005"]["json_valid"]),
    }
    record = {
        "meta": {"python": platform.python_version(), "keys": 2000, "duration_s": 0.4,
                 "runs_each": RUNS, "intervals": INTERVALS, "method": METHOD},
        "order": [f"{METHOD}@{i:g}" for i in INTERVALS],
        "cells": cells, "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for name in record["order"]:
        c = cells[name]
        print(f"{name:32} attempts {c['attempts_min']:5}-{c['attempts_max']:5} "
              f"failures {c['failures_min']:4}-{c['failures_max']:4} "
              f"(total {c['failures_total']:5}) json keys {c['json_keys_min']}-"
              f"{c['json_keys_max']} valid {c['json_valid']} invalid {c['json_invalid']} "
              f"messages {c['messages']}")


if __name__ == "__main__":
    main()
