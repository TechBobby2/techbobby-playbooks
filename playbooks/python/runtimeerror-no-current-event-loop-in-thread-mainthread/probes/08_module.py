#!/usr/bin/env python3
"""loopguard.py: every check five times in a fresh interpreter, plus the stress loop."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_module.json"
DRIVER = ROOT / "sandbox" / "module_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))

CHECKS = [
    "classify_no_current", "classify_no_current_worker", "classify_no_running",
    "classify_closed", "classify_nested_run", "classify_runner_nested",
    "classify_already_running", "classify_another_running", "classify_other_runtime",
    "classify_value_error", "classify_stopped_early", "run_value", "run_twice",
    "run_nested", "running_loop_inside", "running_loop_outside", "run_in_thread_value",
    "run_in_thread_name", "run_in_thread_error", "run_in_thread_cancelled",
    "thread_loop_current", "thread_loop_after", "thread_loop_cancels_pending",
    "thread_loop_in_worker",
    "run_sequential_same_loop", "run_sequential_after_run", "shutdown_cancels",
    "shutdown_empty", "shutdown_closed", "cancel_pending_off_slot",
    "cancel_pending_running_guard", "runner_nested_guard",
]
RUNS = 5
STRESS_RUNS = 5
STRESS_ROUNDS = 50


def main() -> None:
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    cells = {}
    total = 0
    for name in CHECKS:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), name], capture_output=True,
                                  text=True, timeout=60, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{name}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        results = [row["result"] for row in runs]
        cells[name] = {
            "result": runs[0]["result"],
            "ok": all(row["ok"] for row in runs),
            "identical_runs": results.count(results[0]),
        }
    stress_rows = []
    for _ in range(STRESS_RUNS):
        done = subprocess.run([sys.executable, str(DRIVER), "stress"], capture_output=True,
                              text=True, timeout=120, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"stress: exit {done.returncode} {done.stderr[-400:]}")
        stress_rows.append(json.loads(done.stdout.strip().splitlines()[-1]))
    wall = [row["wall_ms"] for row in stress_rows]
    summary = {
        "checks": len(CHECKS), "checks_runs_each": RUNS, "total_check_runs": total,
        "checks_ok": sum(1 for name in CHECKS if cells[name]["ok"]),
        "checks_identical": sum(1 for name in CHECKS if cells[name]["identical_runs"] == RUNS),
        "stress_runs": STRESS_RUNS, "stress_rounds": STRESS_ROUNDS,
        "stress_tasks": stress_rows[0]["tasks"],
        "stress_coroutines": stress_rows[0]["tasks"] * STRESS_RUNS,
        "stress_errors": sum(row["errors"] for row in stress_rows),
        "stress_ms_median": round(statistics.median(wall), 1),
        "stress_ms_min": round(min(wall), 1), "stress_ms_max": round(max(wall), 1),
    }
    record = {"meta": {"runs_each": RUNS, "stress_runs": STRESS_RUNS},
              "order": CHECKS, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in CHECKS:
        cell = cells[name]
        print(f"{name:28} ok={cell['ok']} identical={cell['identical_runs']}/{RUNS} "
              f"{cell['result'][:80]}")


if __name__ == "__main__":
    main()
