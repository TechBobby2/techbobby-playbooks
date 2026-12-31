#!/usr/bin/env python3
"""sqliteconflict.py: 33 function checks x 5 fresh interpreters, plus a 4-thread stress run x 5."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_module.json"
DRIVER = ROOT / "sandbox" / "module_driver.py"
RUNS = 5


def call(mode: str) -> dict:
    done = subprocess.run([sys.executable, str(DRIVER), mode], capture_output=True, text=True,
                          timeout=120, env={"PATH": "/usr/bin:/bin",
                                            "PYTHONDONTWRITEBYTECODE": "1"})
    if done.returncode != 0:
        raise SystemExit(f"module driver {mode}: {done.stderr[-400:]}")
    return json.loads(done.stdout.strip().splitlines()[-1])


def main() -> None:
    runs = [call("checks") for _ in range(RUNS)]
    names = [check["name"] for check in runs[0]["checks"]]
    per_check = {}
    for name in names:
        outcomes = [next(check for check in run["checks"] if check["name"] == name)
                    for run in runs]
        signatures = {json.dumps(row, sort_keys=True, ensure_ascii=False) for row in outcomes}
        per_check[name] = {"ok": all(row["ok"] for row in outcomes), "identical_runs": RUNS if len(signatures) == 1 else 0,
                           "detail": outcomes[0]["detail"]}
    stress = [call("stress") for _ in range(RUNS)]
    summary = {
        "checks": len(names), "checks_ok": sum(1 for name in names if per_check[name]["ok"]),
        "checks_runs_each": RUNS, "checks_identical": sum(1 for name in names
                                                          if per_check[name]["identical_runs"] == RUNS),
        "stress_runs": RUNS,
        "stress_snapshots_5": [row["attempts"] for row in stress],
        "stress_errors": sum(row["errors"] for row in stress),
        "stress_rows": [row["rows"] for row in stress],
    }
    record = {"meta": {"runs_each": RUNS}, "checks": per_check, "stress": stress,
              "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    bad = [name for name in names if not per_check[name]["ok"]]
    if bad:
        print("failed:", bad)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
