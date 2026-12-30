#!/usr/bin/env python3
"""Experiment C: sqlite3 default adapter + PARSE_DECLTYPES round trip, five child runs each."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_sqlite.json"
DRIVER = ROOT / "sandbox" / "sqlite_driver.py"
RUNS = 5
ORDER = ["naive", "aware_us0", "aware_us5"]


def run_once(case: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env["TZ"] = "UTC"
    done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True, text=True,
                          timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{case}: driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    cases = {}
    for case in ORDER:
        runs = [run_once(case) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        cases[case] = first
    summary = {
        "cases": len(ORDER),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for c in ORDER if cases[c]["identical_runs"] == RUNS),
        "naive_read_naive": bool(cases["naive"].get("read_is_naive")),
        "aware_us0_read_error": cases["aware_us0"].get("read_outcome")
        if cases["aware_us0"].get("read_outcome") != "returned" else "",
        "aware_us5_read_naive": bool(cases["aware_us5"].get("read_is_naive")),
        "adapter_deprecation": cases["naive"]["insert_warnings"][0]
        if cases["naive"]["insert_warnings"] else "",
        "converter_deprecation": cases["naive"]["read_warnings"][0]
        if cases["naive"]["read_warnings"] else "",
        "value_dropped": cases["aware_us5"].get("read_value_iso", ""),
    }
    record = {"meta": {"cases": len(ORDER), "runs_each": RUNS, "total_runs": len(ORDER) * RUNS,
                       "python": platform.python_version(),
                       "sqlite": __import__("sqlite3").sqlite_version},
              "order": ORDER, "cases": cases, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in ORDER:
        row = cases[case]
        print(f"{case:12} stored={row['stored_text']!r} -> {row['read_outcome']} "
              f"{row.get('read_value_iso') or row.get('read_message', '')} "
              f"tz={row.get('read_tzinfo')} identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
