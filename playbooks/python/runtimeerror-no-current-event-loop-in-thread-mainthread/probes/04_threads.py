#!/usr/bin/env python3
"""Experiment C: worker threads and the loop they do not share, 5 fresh runs each."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_threads.json"
DRIVER = ROOT / "sandbox" / "threads_driver.py"

CASES = ["worker_get", "two_workers", "worker_own_loop", "worker_asyncio_run",
         "threadpool_worker", "to_thread_worker", "two_loops_isolated"]
RUNS = 5
KEYS = ("outcome", "exc", "message", "message_b", "thread", "same_object")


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
        "worker_message": cells["worker_get"]["message"],
        "worker_a_message": cells["two_workers"]["message"],
        "worker_b_message": cells["two_workers"]["message_b"],
        "worker_own_same": cells["worker_own_loop"]["same_object"],
        "worker_own_after": cells["worker_own_loop"]["message"],
        "worker_run_after": cells["worker_asyncio_run"]["message"],
        "threadpool_message": cells["threadpool_worker"]["message"],
        "to_thread_message": cells["to_thread_worker"]["message"],
        "isolated_same": cells["two_loops_isolated"]["same_object"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:20} identical {cell['identical_runs']}/{RUNS}  {cell['result'][:140]}")


if __name__ == "__main__":
    main()
