#!/usr/bin/env python3
"""INSERT OR IGNORE against four constraint kinds and a refusing signup: six cases x 5."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "13_or_ignore.json"
DRIVER = ROOT / "sandbox" / "or_ignore_driver.py"
CASES = ["unique", "not_null", "check", "foreign_key", "foreign_key_multi_row",
         "register_duplicate"]
RUNS = 5


def main() -> None:
    rows = {}
    for case in CASES:
        outcomes = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True,
                                  text=True, timeout=60,
                                  env={"PATH": "/usr/bin:/bin",
                                       "PYTHONDONTWRITEBYTECODE": "1"})
            if done.returncode != 0:
                raise SystemExit(f"{case}: {done.stderr[-300:]}")
            outcomes.append(json.loads(done.stdout.strip().splitlines()[-1]))
        keys = [json.dumps(row, sort_keys=True) for row in outcomes]
        first = dict(outcomes[0])
        first["identical_runs"] = keys.count(keys[0])
        rows[case] = first
    ignored = sum(1 for case in ("unique", "not_null", "check") if not rows[case]["raised"])
    raised = sum(1 for case in CASES if rows[case]["raised"])
    summary = {"cases": len(CASES), "runs_each": RUNS, "total_runs": len(CASES) * RUNS,
               "identical": sum(1 for case in CASES if rows[case]["identical_runs"] == RUNS),
               "ignored": ignored, "raised": raised,
               "fk_name": rows["foreign_key"]["name"], "fk_code": rows["foreign_key"]["code"]}
    record = {"meta": {"runs_each": RUNS}, "order": CASES, "cases": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        print(f"{case:24} {rows[case]['result'][:70]!r} identical {rows[case]['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
