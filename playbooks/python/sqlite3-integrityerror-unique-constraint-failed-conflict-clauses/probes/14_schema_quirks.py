#!/usr/bin/env python3
"""Key-column NULLs (integer, text, WITHOUT ROWID) and the duplicate check: six cases x 5."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "14_schema_quirks.json"
DRIVER = ROOT / "sandbox" / "quirks_driver.py"
CASES = ["integer_pk_nulls", "text_pk_nulls", "text_pk_not_null", "without_rowid_pk_nulls",
         "duplicate_precheck", "duplicate_index_refused"]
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
    summary = {"cases": len(CASES), "runs_each": RUNS, "total_runs": len(CASES) * RUNS,
               "identical": sum(1 for case in CASES if rows[case]["identical_runs"] == RUNS),
               "integer_pk_null_rows": rows["integer_pk_nulls"]["rows_after"],
               "text_pk_null_rows": rows["text_pk_nulls"]["rows_after"],
               "duplicate_groups": rows["duplicate_precheck"]["groups"]}
    record = {"meta": {"runs_each": RUNS}, "order": CASES, "cases": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        print(f"{case:24} {rows[case]['result'][:90]!r} identical {rows[case]['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
