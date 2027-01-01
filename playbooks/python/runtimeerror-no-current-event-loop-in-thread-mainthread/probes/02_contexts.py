#!/usr/bin/env python3
"""Experiment A: where get_event_loop() returns a loop and where it raises, 5 fresh runs each."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_contexts.json"
DRIVER = ROOT / "sandbox" / "contexts_driver.py"

CASES = ["fresh_main", "after_run", "after_set_none", "closed_current",
         "inside_coroutine", "worker_thread", "worker_with_loop", "worker_sets_loop"]
RUNS = 5
KEYS = ("outcome", "exc", "message", "loop_type", "same_object", "is_closed", "is_running",
        "warning", "warning_category", "warning_count", "thread", "detail")


def signature(row: dict) -> str:
    return json.dumps({key: row.get(key) for key in KEYS}, sort_keys=True)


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
        sigs = [signature(row) for row in runs]
        first = {key: runs[0].get(key) for key in KEYS}
        first["result"] = runs[0]["result"]
        first["identical_runs"] = sigs.count(sigs[0])
        cells[case] = first
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical_cells": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "raised_cases": sum(1 for case in CASES if cells[case]["outcome"] == "raised"),
        "returned_cases": sum(1 for case in CASES if cells[case]["outcome"] == "returned"),
        "fresh_main_same_object": cells["fresh_main"]["same_object"],
        "fresh_main_warning": cells["fresh_main"]["warning"],
        "fresh_main_warning_count": cells["fresh_main"]["warning_count"],
        "after_run_message": cells["after_run"]["message"],
        "after_run_exc": cells["after_run"]["exc"],
        "set_none_message": cells["after_set_none"]["message"],
        "closed_current_is_closed": cells["closed_current"]["is_closed"],
        "closed_current_same_object": cells["closed_current"]["same_object"],
        "inside_same_object": cells["inside_coroutine"]["same_object"],
        "inside_is_running": cells["inside_coroutine"]["is_running"],
        "worker_message": cells["worker_thread"]["message"],
        "worker_sets_message": cells["worker_sets_loop"]["message"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:17} identical {cell['identical_runs']}/{RUNS}  {cell['result'][:120]}")


if __name__ == "__main__":
    main()
