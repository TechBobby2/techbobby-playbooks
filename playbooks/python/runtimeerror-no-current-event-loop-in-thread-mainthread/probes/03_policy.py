#!/usr/bin/env python3
"""Experiment B: the policy's thread-local slot across state changes, 5 fresh runs each."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_policy.json"
DRIVER = ROOT / "sandbox" / "policy_driver.py"

CASES = ["first_call_warns_once", "run_then_get", "get_then_run_orphan", "closed_run_error",
         "set_none_then_get", "nested_run", "runner_two_runs", "run_twice"]
RUNS = 5
KEYS = ("outcome", "exc", "message", "same_object", "is_closed", "warning_count",
        "warning", "warning_category", "run_value", "old_open")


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
        "first_warning_count": cells["first_call_warns_once"]["warning_count"],
        "first_warning": cells["first_call_warns_once"]["warning"],
        "first_warning_category": cells["first_call_warns_once"]["warning_category"],
        "after_run_message": cells["run_then_get"]["message"],
        "orphan_open": cells["get_then_run_orphan"]["old_open"],
        "closed_run_message": cells["closed_run_error"]["message"],
        "set_none_message": cells["set_none_then_get"]["message"],
        "nested_message": cells["nested_run"]["message"],
        "runner_same_loop": cells["runner_two_runs"]["same_object"],
        "runner_closed": cells["runner_two_runs"]["is_closed"],
        "runner_after_message": cells["runner_two_runs"]["message"],
        "run_twice_message": cells["run_twice"]["message"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:20} identical {cell['identical_runs']}/{RUNS}  {cell['result'][:130]}")


if __name__ == "__main__":
    main()
