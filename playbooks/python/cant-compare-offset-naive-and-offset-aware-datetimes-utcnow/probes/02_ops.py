#!/usr/bin/env python3
"""Experiment A: seven operations on a naive/aware pair, five fresh interpreters each."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_ops.json"
DRIVER = ROOT / "sandbox" / "ops_driver.py"
RUNS = 5
ORDER = ["lt", "sub", "eq", "in", "sorted", "max", "dict"]


def run_once(op: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = "UTC"
    done = subprocess.run([sys.executable, str(DRIVER), op], capture_output=True, text=True,
                          timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{op}: driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    ops = {}
    for op in ORDER:
        runs = [run_once(op) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        ops[op] = first
    summary = {
        "ops": len(ORDER),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for op in ORDER if ops[op]["identical_runs"] == RUNS),
        "typeerror": sum(1 for op in ORDER if ops[op]["outcome"] == "TypeError"),
        "compare_errors": sum(1 for op in ORDER if "can't compare" in ops[op].get("message", "")),
        "subtract_errors": sum(1 for op in ORDER if "can't subtract" in ops[op].get("message", "")),
        "returned_false": sum(1 for op in ORDER
                              if ops[op]["outcome"] == "returned" and ops[op]["value_repr"] == "False"),
        "keyerror": sum(1 for op in ORDER if ops[op]["outcome"] == "KeyError"),
    }
    record = {"meta": {"ops": len(ORDER), "runs_each": RUNS, "total_runs": len(ORDER) * RUNS,
                       "python": platform.python_version(),
                       "naive": ops["lt"]["naive"], "aware": ops["lt"]["aware"]},
              "order": ORDER, "ops": ops, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for op in ORDER:
        row = ops[op]
        print(f"{row['symbol']:12} -> {row['outcome']:10} "
              f"{row.get('message') or row.get('value_repr') or ''} "
              f"identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
