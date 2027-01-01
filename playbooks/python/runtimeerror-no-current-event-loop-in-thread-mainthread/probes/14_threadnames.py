#!/usr/bin/env python3
"""The thread name a stdlib threaded HTTP server puts in the missing-loop message.

Five fresh interpreters under CPython 3.12.16 and under CPython 3.14.10. The 3.14
interpreter is the standalone build under .pythons/ that probes/12_py314.py uses.
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "14_threadnames.json"
DRIVER = ROOT / "sandbox" / "threadname_driver.py"
PY314 = pathlib.Path(os.environ.get(
    "ARTICLE105_PY314",
    ROOT / ".pythons" / "cpython-3.14.10-linux-x86_64-gnu" / "bin" / "python3.14"))

CASES = ["threaded_http"]
RUNS = 5
KEYS = ("outcome", "exc", "message", "thread")


def version_of(python: str) -> dict:
    done = subprocess.run([python, "-c",
                           "import json, platform; print(json.dumps({"
                           "'version': platform.python_version(), "
                           "'implementation': platform.python_implementation(), "
                           "'compiler': platform.python_compiler()}))"],
                          capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise SystemExit(f"interpreter probe failed for {python}: {done.stderr[-300:]}")
    info = json.loads(done.stdout.strip().splitlines()[-1])
    info["command"] = python
    return info


def signature(row: dict) -> str:
    return json.dumps({key: row.get(key) for key in KEYS}, sort_keys=True)


def run_column(python: str) -> dict:
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    cells = {}
    for case in CASES:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([python, str(DRIVER)], capture_output=True, text=True,
                                  timeout=90, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{case}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        sigs = [signature(row) for row in runs]
        first = {key: runs[0].get(key) for key in KEYS if key in runs[0]}
        first["result"] = runs[0]["result"]
        first["identical_runs"] = sigs.count(sigs[0])
        cells[case] = first
    return cells


def main() -> None:
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("run this probe with the host CPython 3.12 interpreter")
    if not PY314.exists():
        raise SystemExit(f"python 3.14 not found at {PY314}")
    py312 = version_of(sys.executable)
    py314 = version_of(str(PY314))
    cells = {"3.12": run_column(sys.executable), "3.14": run_column(str(PY314))}
    case = CASES[0]
    summary = {
        "cases": len(CASES), "runs_each": RUNS,
        "runs_312": len(CASES) * RUNS, "runs_314": len(CASES) * RUNS,
        "total_runs": len(CASES) * RUNS * 2,
        "identical_312": sum(1 for name in CASES
                             if cells["3.12"][name]["identical_runs"] == RUNS),
        "identical_314": sum(1 for name in CASES
                             if cells["3.14"][name]["identical_runs"] == RUNS),
        "thread_name": cells["3.12"][case]["thread"],
        "thread_name_314": cells["3.14"][case]["thread"],
        "message": cells["3.12"][case]["message"],
        "same_both": cells["3.12"][case]["result"] == cells["3.14"][case]["result"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES,
                       "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")},
              "interpreters": {"3.12": py312, "3.14": py314},
              "order": CASES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for label in ("3.12", "3.14"):
        print(f"{label}: {cells[label][case]['result']} "
              f"({cells[label][case]['identical_runs']} of {RUNS} identical)")


if __name__ == "__main__":
    main()
