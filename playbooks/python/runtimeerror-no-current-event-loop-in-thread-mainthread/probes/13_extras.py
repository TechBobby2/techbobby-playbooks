#!/usr/bin/env python3
"""run_coroutine_threadsafe(): waiting from the loop's own thread against another thread.

Five fresh interpreters per case on CPython 3.12.16: the same thread that runs the loop calls
run_coroutine_threadsafe() and waits with future.result(timeout=0.3); a second case calls it
from another thread while the owner thread runs the loop.
"""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "13_extras.json"
DRIVER = ROOT / "sandbox" / "extras_driver.py"

CASES = ["same_thread", "other_thread"]
RUNS = 5
TIMEOUT_MS = 300


def main() -> None:
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    cells = {}
    total = 0
    for case in CASES:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True,
                                  text=True, timeout=60, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{case}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        outcomes = [f"{row['outcome']}|{row.get('value')}|{row.get('done_at_timeout')}"
                    for row in runs]
        elapsed = [row["elapsed_ms"] for row in runs]
        first = {key: value for key, value in runs[0].items() if key != "elapsed_ms"}
        first["elapsed_ms_median"] = round(statistics.median(elapsed), 1)
        first["elapsed_ms_min"] = min(elapsed)
        first["elapsed_ms_max"] = max(elapsed)
        first["identical_runs"] = outcomes.count(outcomes[0])
        first["result"] = runs[0]["result"]
        cells[case] = first
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "timeout_ms": TIMEOUT_MS,
        "same_thread_outcome": cells["same_thread"]["outcome"],
        "same_thread_exc": cells["same_thread"].get("exc", ""),
        "same_thread_done_at_timeout": cells["same_thread"]["done_at_timeout"],
        "same_thread_ms_median": cells["same_thread"]["elapsed_ms_median"],
        "same_thread_ms_min": cells["same_thread"]["elapsed_ms_min"],
        "same_thread_ms_max": cells["same_thread"]["elapsed_ms_max"],
        "other_thread_value": cells["other_thread"]["value"],
        "other_thread_ms_median": cells["other_thread"]["elapsed_ms_median"],
        "other_thread_ms_min": cells["other_thread"]["elapsed_ms_min"],
        "other_thread_ms_max": cells["other_thread"]["elapsed_ms_max"],
        "same_thread_result": (f"{cells['same_thread']['outcome']} after "
                               f"{cells['same_thread']['elapsed_ms_median']} ms "
                               f"(timeout {TIMEOUT_MS} ms) done_at_timeout="
                               f"{cells['same_thread']['done_at_timeout']}"),
        "other_thread_result": (f"returned {cells['other_thread']['value']} in "
                                f"{cells['other_thread']['elapsed_ms_median']} ms from another "
                                f"thread"),
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES},
              "order": CASES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        print(case, cells[case]["result"])


if __name__ == "__main__":
    main()
