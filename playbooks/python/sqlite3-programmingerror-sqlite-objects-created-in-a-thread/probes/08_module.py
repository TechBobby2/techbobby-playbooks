#!/usr/bin/env python3
"""threadsafe_sqlite.py: every check five times in a fresh interpreter, plus the stress loop."""
from __future__ import annotations

import json
import os
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_module.json"
DRIVER = ROOT / "sandbox" / "module_driver.py"

RUNS = 5
STRESS_RUNS = 5


def main() -> None:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": os.environ.get("HOME", "/tmp"),
           "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    checks_order = None
    gathered: dict[str, list[dict]] = {}
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, str(DRIVER), "all"], capture_output=True,
                              text=True, timeout=120, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"module: exit {done.returncode} {done.stderr[-400:]}")
        payload = json.loads(done.stdout.strip().splitlines()[-1])["checks"]
        checks_order = list(payload)
        for name, row in payload.items():
            gathered.setdefault(name, []).append(row)
    cells = {}
    for name in checks_order:
        rows = gathered[name]
        results = [row["result"] for row in rows]
        cells[name] = {"result": results[0], "ok": all(row["ok"] for row in rows),
                       "identical_runs": results.count(results[0])}
    stress_rows = []
    for _ in range(STRESS_RUNS):
        done = subprocess.run([sys.executable, str(DRIVER), "stress"], capture_output=True,
                              text=True, timeout=180, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"stress: exit {done.returncode} {done.stderr[-400:]}")
        stress_rows.append(json.loads(done.stdout.strip().splitlines()[-1]))
    wall = [row["wall_ms"] for row in stress_rows]
    summary = {
        "checks": len(checks_order), "checks_runs_each": RUNS,
        "total_check_runs": len(checks_order) * RUNS,
        "checks_ok": sum(1 for name in checks_order if cells[name]["ok"]),
        "checks_identical": sum(1 for name in checks_order
                                if cells[name]["identical_runs"] == RUNS),
        "stress_runs": STRESS_RUNS, "stress_rounds": stress_rows[0]["rounds"],
        "stress_threads": stress_rows[0]["threads"], "stress_ops": stress_rows[0]["ops"],
        "stress_calls": stress_rows[0]["calls"],
        "stress_total_calls": stress_rows[0]["calls"] * STRESS_RUNS,
        "stress_errors": sum(row["errors"] for row in stress_rows),
        "stress_rows_all": [row["rows"] for row in stress_rows],
        "stress_ms_median": round(statistics.median(wall), 1),
        "stress_ms_min": round(min(wall), 1), "stress_ms_max": round(max(wall), 1),
    }
    record = {"meta": {"runs_each": RUNS, "stress_runs": STRESS_RUNS},
              "order": checks_order, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in checks_order:
        cell = cells[name]
        print(f"{name:36} ok={cell['ok']} identical={cell['identical_runs']}/{RUNS} "
              f"{cell['result'][:60]}")


if __name__ == "__main__":
    main()
