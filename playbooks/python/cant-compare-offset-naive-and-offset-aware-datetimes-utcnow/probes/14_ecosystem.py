#!/usr/bin/env python3
"""pandas on this host, 5 fresh child interpreters; whether Django, boto3 and psycopg are installed."""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "14_ecosystem.json"
DRIVER = ROOT / "sandbox" / "ecosystem_driver.py"
RUNS = 5
CHECKED = ["django", "boto3", "botocore", "psycopg", "psycopg2", "pandas"]


def run_once() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = "UTC"
    done = subprocess.run([sys.executable, str(DRIVER)], capture_output=True, text=True,
                          timeout=120, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    runs = [run_once() for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    installed = {name: importlib.util.find_spec(name) is not None for name in CHECKED}
    summary = {
        "runs": RUNS,
        "identical_all": 1 if first["identical_runs"] == RUNS else 0,
        "pandas_version": first["pandas"],
        "lt_typeerror": 1 if first["lt_outcome"] == "TypeError" else 0,
        "lt_message": first["lt_message"],
        "eq_outcome": first["eq_outcome"],
        "installed": installed,
    }
    record = {"meta": {"runs": RUNS, "python": platform.python_version()},
              "row": first, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    if first["identical_runs"] != RUNS:
        raise SystemExit("pandas rows did not repeat across runs")


if __name__ == "__main__":
    main()
