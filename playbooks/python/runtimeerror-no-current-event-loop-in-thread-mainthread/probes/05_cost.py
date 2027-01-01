#!/usr/bin/env python3
"""Experiment D: what one call costs for six ways to get a loop, 5 repeats each in fresh processes."""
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

METHODS = ["get_event_loop", "run_until_complete", "asyncio_run",
           "new_event_loop_close", "runner_new", "runner_reuse"]
REPS = 5
CALLS = 1000


def main() -> None:
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    rows = {}
    total = 0
    for method in METHODS:
        samples = []
        for _ in range(REPS):
            done = subprocess.run([sys.executable, str(DRIVER), method, str(CALLS)],
                                  capture_output=True, text=True, timeout=120, env=env,
                                  cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{method}: exit {done.returncode} {done.stderr[-400:]}")
            samples.append(json.loads(done.stdout.strip().splitlines()[-1])["wall_ms"])
        total += REPS
        per_call = [value * 1000 / CALLS for value in samples]
        rows[method] = {
            "method": method, "calls": CALLS, "reps": REPS,
            "median_ms": round(statistics.median(samples), 3),
            "min_ms": round(min(samples), 3), "max_ms": round(max(samples), 3),
            "median_us_each": round(statistics.median(per_call), 3),
            "min_us_each": round(min(per_call), 3), "max_us_each": round(max(per_call), 3),
            "samples_ms": [round(value, 3) for value in samples],
        }
    resource_rows = []
    for _ in range(REPS):
        done = subprocess.run([sys.executable, str(DRIVER), "resources"], capture_output=True,
                              text=True, timeout=120, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"resources: exit {done.returncode} {done.stderr[-400:]}")
        resource_rows.append(json.loads(done.stdout.strip().splitlines()[-1]))
    per_loop = [row["bytes_per_loop"] for row in resource_rows]
    kinds = resource_rows[0]["fd_types"]
    owners = [owner["attr"] for owner in resource_rows[0]["fd_owners"] if owner["in_new"]]
    resources = {
        "runs": REPS, "loops": 100,
        "fd_delta": resource_rows[0]["fd_delta"],
        "fd_restored": all(row["fd_restored"] for row in resource_rows),
        "fd_delta_identical": sum(1 for row in resource_rows
                                  if row["fd_delta"] == resource_rows[0]["fd_delta"]),
        "fd_eventpoll": kinds.count("eventpoll"),
        "fd_sockets": kinds.count("socket"),
        "fd_owner_attrs": owners,
        "fd_types_identical": sum(1 for row in resource_rows
                                  if row["fd_types"] == kinds and row["fd_owners"] == resource_rows[0]["fd_owners"]),
        "bytes_per_loop_median": round(statistics.median(per_loop), 1),
        "bytes_per_loop_min": round(min(per_loop), 1),
        "bytes_per_loop_max": round(max(per_loop), 1),
    }
    summary = {
        "methods": len(METHODS), "reps": REPS, "total_runs": total, "calls": CALLS,
        "total_calls": len(METHODS) * REPS * CALLS,
        "get_event_loop_us_each": rows["get_event_loop"]["median_us_each"],
        "run_until_complete_us_each": rows["run_until_complete"]["median_us_each"],
        "asyncio_run_us_each": rows["asyncio_run"]["median_us_each"],
        "new_event_loop_close_us_each": rows["new_event_loop_close"]["median_us_each"],
        "runner_new_us_each": rows["runner_new"]["median_us_each"],
        "runner_reuse_us_each": rows["runner_reuse"]["median_us_each"],
    }
    record = {"meta": {"calls": CALLS, "reps": REPS}, "order": METHODS,
              "rows": rows, "resources": resources, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for method in METHODS:
        row = rows[method]
        print(f"{method:21} median {row['median_ms']:8.3f} ms  "
              f"{row['median_us_each']:7.3f} us/call "
              f"({row['min_us_each']:.3f}-{row['max_us_each']:.3f})")


if __name__ == "__main__":
    main()
