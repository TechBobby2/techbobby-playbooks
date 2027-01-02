#!/usr/bin/env python3
"""Probe 12: does a per-request connection hit `database is locked` under 4 writing threads?

Three timeout settings x 5 fresh processes x 1,000 calls of connect -> INSERT -> commit ->
SELECT -> close on 4 threads. Writes results/12_busy.json.
"""
from __future__ import annotations

import json
import pathlib
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "12_busy.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402
from busy_driver import CALLS, CASES, THREADS  # noqa: E402

REPS = 5
ORDER = list(CASES)


def main() -> None:
    cells = {}
    all_runs = []
    for case in ORDER:
        runs = [run_driver("busy_driver.py", case, timeout=300) for _ in range(REPS)]
        all_runs.extend(runs)
        locked = [run["locked"] for run in runs]
        ok = [run["ok"] for run in runs]
        rows = [run["rows"] for run in runs]
        stages = {stage: [run["locked_by_stage"][stage] for run in runs]
                  for stage in ("connect", "insert", "commit", "select")}
        first = dict(runs[0])
        first["runs"] = REPS
        first["locked_all"] = locked
        first["ok_all"] = ok
        first["rows_all"] = rows
        first["locked_by_stage_all"] = stages
        first["locked_total"] = sum(locked)
        first["locked_median"] = statistics.median(locked)
        first["locked_min"] = min(locked)
        first["locked_max"] = max(locked)
        first["locked_pct_median"] = round(100.0 * statistics.median(locked) / CALLS, 1)
        first["locked_pct_total"] = round(100.0 * sum(locked) / (CALLS * REPS), 1)
        first["ok_median"] = statistics.median(ok)
        first["rows_median"] = statistics.median(rows)
        first["identical_runs"] = sum(
            1 for run in runs
            if (run["locked"], run["ok"], run["rows"], run["locked_by_stage"], run["other"])
            == (runs[0]["locked"], runs[0]["ok"], runs[0]["rows"], runs[0]["locked_by_stage"],
                runs[0]["other"]))
        cells[case] = first
    summary = {"cases": len(ORDER), "reps": REPS, "calls": CALLS, "threads": THREADS,
               "calls_per_case": CALLS * REPS, "total_calls": len(ORDER) * REPS * CALLS}
    record = {"meta": {"reps": REPS, "calls": CALLS, "threads": THREADS}, "order": ORDER,
              "cells": cells, "summary": summary, "runs": all_runs}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in ORDER:
        cell = cells[case]
        print(f"{case:22} timeout={cell['timeout_s']:>5} locked={cell['locked_all']} "
              f"ok={cell['ok_all']} rows={cell['rows_all']} stages={cell['locked_by_stage_all']} "
              f"identical={cell['identical_runs']}/{REPS} journal={cell['journal_mode']}")


if __name__ == "__main__":
    main()
