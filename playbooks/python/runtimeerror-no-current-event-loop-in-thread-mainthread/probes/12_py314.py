#!/usr/bin/env python3
"""Python 3.12.16 against Python 3.14.10: the same comparison scenarios, 5 fresh runs each.

The 3.14 interpreter is a standalone CPython build installed with uv under .pythons/ in this
project; it is not the host's system interpreter. Both columns run the same driver file.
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
OUT = ROOT / "results" / "12_py314.json"
DRIVER = ROOT / "sandbox" / "compare_driver.py"
PY314 = pathlib.Path(os.environ.get(
    "ARTICLE105_PY314",
    ROOT / ".pythons" / "cpython-3.14.10-linux-x86_64-gnu" / "bin" / "python3.14"))

CASES = ["fresh_main", "fresh_run_until", "after_run", "get_then_run", "after_set_none",
         "closed_current", "inside_coroutine", "worker_thread", "worker_sets_loop",
         "runner_two_runs", "run_twice", "loop_factory_keeps_slot"]
RUNS = 5
KEYS = ("outcome", "exc", "message", "loop_type", "same_object", "is_closed", "is_running",
        "warning_count", "warning", "warning_category", "stage", "run_value", "old_open",
        "value", "kept", "loop_open", "run_error")

PROBE = r"""
import asyncio, json, platform, selectors, sys
try:
    policy = type(asyncio.get_event_loop_policy()).__name__
    module = type(asyncio.get_event_loop_policy()).__module__
except Exception as exc:
    policy, module = "unavailable: " + type(exc).__name__, ""
loop = asyncio.new_event_loop()
print(json.dumps({
    "version": platform.python_version(),
    "implementation": platform.python_implementation(),
    "compiler": platform.python_compiler(),
    "build": " ".join(platform.python_build()),
    "executable": sys.executable,
    "policy": policy, "policy_module": module,
    "event_loop_class": type(loop).__name__,
    "event_loop_module": type(loop).__module__,
    "selector": selectors.DefaultSelector.__name__,
    "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
}))
loop.close()
"""


def interpreter(python: str) -> dict:
    done = subprocess.run([python, "-c", PROBE], capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise SystemExit(f"interpreter probe failed for {python}: {done.stderr[-300:]}")
    info = json.loads(done.stdout.strip().splitlines()[-1])
    exe = pathlib.Path(info["executable"])
    try:
        info["executable"] = str(exe.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        pass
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
            done = subprocess.run([python, str(DRIVER), case], capture_output=True,
                                  text=True, timeout=60, env=env, cwd=str(ROOT / "sandbox"))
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
    py312 = interpreter(sys.executable)
    py314 = interpreter(str(PY314))
    if not py312["version"].startswith("3.12") or not py314["version"].startswith("3.14"):
        raise SystemExit(f"unexpected interpreters: {py312['version']} and {py314['version']}")
    cells = {"3.12": run_column(sys.executable), "3.14": run_column(str(PY314))}
    different = [case for case in CASES
                 if cells["3.12"][case]["result"] != cells["3.14"][case]["result"]]
    same = [case for case in CASES if case not in different]
    summary = {
        "cases": len(CASES), "runs_each": RUNS,
        "runs_312": len(CASES) * RUNS, "runs_314": len(CASES) * RUNS,
        "total_runs": len(CASES) * RUNS * 2,
        "identical_312": sum(1 for case in CASES if cells["3.12"][case]["identical_runs"] == RUNS),
        "identical_314": sum(1 for case in CASES if cells["3.14"][case]["identical_runs"] == RUNS),
        "different_cases": different, "same_cases": same,
        "different_count": len(different), "same_count": len(same),
        "py312_fresh_warning_count": cells["3.12"]["fresh_main"]["warning_count"],
        "py312_fresh_result": cells["3.12"]["fresh_main"]["result"],
        "py314_fresh_result": cells["3.14"]["fresh_main"]["result"],
        "py314_fresh_message": cells["3.14"]["fresh_main"]["message"],
        "py312_control_result": cells["3.12"]["fresh_run_until"]["result"],
        "py314_control_result": cells["3.14"]["fresh_run_until"]["result"],
        "py312_after_run_result": cells["3.12"]["after_run"]["result"],
        "py314_after_run_result": cells["3.14"]["after_run"]["result"],
        "py312_worker_sets_result": cells["3.12"]["worker_sets_loop"]["result"],
        "py314_worker_sets_result": cells["3.14"]["worker_sets_loop"]["result"],
        "loop_factory_312": cells["3.12"]["loop_factory_keeps_slot"]["result"],
        "loop_factory_314": cells["3.14"]["loop_factory_keeps_slot"]["result"],
        "loop_factory_kept_312": cells["3.12"]["loop_factory_keeps_slot"]["kept"],
        "loop_factory_kept_314": cells["3.14"]["loop_factory_keeps_slot"]["kept"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES,
                       "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")},
              "interpreters": {"3.12": py312, "3.14": py314},
              "order": CASES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"python_312": py312, "python_314": py314}, ensure_ascii=False, indent=1))
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        print(f"{case:24} 3.12: {cells['3.12'][case]['result'][:70]}")
        print(f"{'':24} 3.14: {cells['3.14'][case]['result'][:70]}")


if __name__ == "__main__":
    main()
