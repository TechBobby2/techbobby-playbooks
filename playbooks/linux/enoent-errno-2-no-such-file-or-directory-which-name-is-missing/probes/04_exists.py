#!/usr/bin/env python3
"""Experiment C: exists(), lexists() and open() side by side, as a non-root user."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_exists.json"
DRIVER = ROOT / "sandbox" / "exists_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))

import exists_driver  # noqa: E402

RUNS = 5
ORDER = list(exists_driver.CASES)


def run_once(name: str) -> dict:
    folder = tempfile.mkdtemp(prefix=f"enoent-c-{name}-")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([sys.executable, str(DRIVER), name], cwd=folder,
                              capture_output=True, text=True, timeout=60, env=env)
        if done.returncode != 0:
            raise RuntimeError(f"{name}: driver exited {done.returncode}: {done.stderr[-300:]}")
        return json.loads(done.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    cases = {}
    for name in ORDER:
        runs = [run_once(name) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        cases[name] = first
    summary = {
        "cases": len(ORDER),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for n in ORDER if cases[n]["identical_runs"] == RUNS),
        "euid": cases[ORDER[0]]["euid"],
        "root": cases[ORDER[0]]["euid"] == 0,
        "exists_false": sum(1 for n in ORDER if not cases[n]["exists"]),
        "exists_false_open_enoent": sum(1 for n in ORDER
                                        if not cases[n]["exists"] and cases[n]["open_errno"] == 2),
        "exists_false_open_eacces": sum(1 for n in ORDER
                                        if not cases[n]["exists"] and cases[n]["open_errno"] == 13),
        "lexists_true": sum(1 for n in ORDER if cases[n]["lexists"]),
        "exists_true_open_eacces": sum(1 for n in ORDER
                                       if cases[n]["exists"] and cases[n]["open_errno"] == 13),
        "open_ok": sum(1 for n in ORDER if cases[n]["open_ok"]),
    }
    record = {"meta": {"cases": len(ORDER), "runs_each": RUNS,
                       "total_runs": len(ORDER) * RUNS,
                       "python": platform.python_version(), "euid": cases[ORDER[0]]["euid"],
                       "summary": summary},
              "order": ORDER, "cases": cases, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in ORDER:
        row = cases[name]
        print(f"{name:16} exists={str(row['exists']):5} lexists={str(row['lexists']):5} "
              f"access={str(row['access_f_ok']):5} open_ok={str(row['open_ok']):5} "
              f"errno={row['open_errno']} identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
