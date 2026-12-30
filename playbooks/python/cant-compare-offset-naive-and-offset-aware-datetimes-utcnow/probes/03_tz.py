#!/usr/bin/env python3
"""Experiment B: the utcnow().timestamp() error under five TZ values, five child runs each."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_tz.json"
DRIVER = ROOT / "sandbox" / "tz_driver.py"
RUNS = 5
ORDER = ["UTC", "Europe/London", "Asia/Seoul", "America/New_York", "Asia/Kolkata"]


def run_once(tz: str) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    env.pop("TZ", None)
    env["TZ"] = tz
    done = subprocess.run([sys.executable, "-W", "ignore", str(DRIVER), tz],
                          capture_output=True, text=True, timeout=60, env=env)
    if done.returncode != 0:
        raise RuntimeError(f"{tz}: driver exited {done.returncode}: {done.stderr[-300:]}")
    return json.loads(done.stdout)


def main() -> None:
    rows = {}
    for tz in ORDER:
        runs = [run_once(tz) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        rows[tz] = first
    summary = {
        "timezones": len(ORDER),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for tz in ORDER if rows[tz]["identical_runs"] == RUNS),
        "utc_error": rows["UTC"]["error_s"],
        "london_error": rows["Europe/London"]["error_s"],
        "seoul_error": rows["Asia/Seoul"]["error_s"],
        "newyork_error": rows["America/New_York"]["error_s"],
        "kolkata_error": rows["Asia/Kolkata"]["error_s"],
        "london_summer": rows["Europe/London"]["summer_error_s"],
        "newyork_summer": rows["America/New_York"]["summer_error_s"],
        "seoul_summer": rows["Asia/Seoul"]["summer_error_s"],
        "max_abs": max(abs(rows[tz]["error_s"]) for tz in ORDER),
    }
    record = {"meta": {"timezones": len(ORDER), "runs_each": RUNS,
                       "total_runs": len(ORDER) * RUNS, "python": platform.python_version()},
              "order": ORDER, "tz": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for tz in ORDER:
        row = rows[tz]
        print(f"{tz:18} error={row['error_s']:>7} s tzname={row['tzname']} "
              f"winter={row['winter_error_s']:>7} summer={row['summer_error_s']:>7} "
              f"identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
