#!/usr/bin/env python3
"""Extra checks: astimezone vs replace, the utcnow warning, and strptime Z vs %z."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "05_extra.json"
SANDBOX = ROOT / "sandbox"
RUNS = 5
TZS = ["UTC", "Asia/Seoul", "America/New_York"]


def child(argv: list[str], tz: str | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    if tz is None:
        env.pop("TZ", None)
    else:
        env["TZ"] = tz
    return subprocess.run(argv, capture_output=True, text=True, timeout=60, env=env,
                          cwd=str(SANDBOX))


def astimezone_rows() -> dict:
    rows = {}
    for tz in TZS:
        runs = []
        for _ in range(RUNS):
            done = child([sys.executable, "astimezone_driver.py", tz], tz=tz)
            if done.returncode != 0:
                raise RuntimeError(done.stderr[-300:])
            runs.append(json.loads(done.stdout))
        keys = [json.dumps(row, sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        rows[tz] = first
    return rows


def warning_rows() -> dict:
    modes = {
        "direct": [sys.executable, "warn_main.py"],
        "import": [sys.executable, "-c", "import warn_lib"],
        "import_always": [sys.executable, "-W", "always", "-c", "import warn_lib"],
    }
    rows = {}
    for mode, argv in modes.items():
        counts = []
        message = ""
        for _ in range(RUNS):
            done = child(argv)
            lines = [line for line in done.stderr.splitlines() if "DeprecationWarning" in line]
            counts.append(len(lines))
            if lines:
                message = lines[0].split("DeprecationWarning: ", 1)[-1]
        rows[mode] = {"warnings": counts[0], "identical_runs": counts.count(counts[0]),
                      "message": message}
    return rows


def strptime_rows() -> dict:
    runs = []
    for _ in range(RUNS):
        done = child([sys.executable, "strptime_driver.py"])
        if done.returncode != 0:
            raise RuntimeError(done.stderr[-300:])
        runs.append(json.loads(done.stdout))
    keys = [json.dumps(row, sort_keys=True) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    return first


def main() -> None:
    astimezone = astimezone_rows()
    warnings_rows = warning_rows()
    strptime = strptime_rows()
    summary = {
        "tz_count": len(TZS),
        "runs_each": RUNS,
        "astimezone_seoul_diff": astimezone["Asia/Seoul"]["diff_s"],
        "astimezone_newyork_diff": astimezone["America/New_York"]["diff_s"],
        "astimezone_utc_diff": astimezone["UTC"]["diff_s"],
        "warn_direct": warnings_rows["direct"]["warnings"],
        "warn_import": warnings_rows["import"]["warnings"],
        "warn_import_always": warnings_rows["import_always"]["warnings"],
        "literal_z_tzinfo": strptime["literal_z_tzinfo"],
        "percent_z_tzinfo": strptime["percent_z_tzinfo"],
        "fromisoformat_tzinfo": strptime["fromisoformat_tzinfo"],
    }
    record = {"meta": {"runs_each": RUNS, "python": platform.python_version()},
              "astimezone": astimezone, "warnings": warnings_rows,
              "strptime": strptime, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for tz in TZS:
        row = astimezone[tz]
        print(f"astimezone {tz:18} -> {row['astimezone']} vs replace {row['replace']} "
              f"diff={row['diff_s']} s")
    for mode, row in warnings_rows.items():
        print(f"warning {mode:14} -> {row['warnings']} per run, identical {row['identical_runs']}")
    print("strptime:", strptime["literal_z_tzinfo"], strptime["percent_z_tzinfo"],
          strptime["fromisoformat_tzinfo"])


if __name__ == "__main__":
    main()
