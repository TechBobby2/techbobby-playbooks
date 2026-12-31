#!/usr/bin/env python3
"""Edge cases: eighteen cases run five times each in fresh child interpreters."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_edges.json"
DRIVER = ROOT / "sandbox" / "edge_driver.py"
CASES = ["missing_table", "partial_target_none", "partial_upsert_refused",
         "ignore_swallows_not_null", "do_nothing_keeps_not_null", "upsert_many_rolls_back",
         "operational_classify", "quote_non_string", "row_count_quoted",
         "partial_target_where", "without_rowid_nothing",
         "upsert_many_autocommit_rollback", "upsert_many_caller_commit_kept",
         "upsert_many_caller_error_kept", "null_composite_upsert", "partial_leaves_index",
         "falsy_values", "rowid_code"]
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
        rows[case] = {"result": outcomes[0]["result"],
                      "identical_runs": keys.count(keys[0])}
    summary = {"cases": len(CASES), "runs_each": RUNS, "total_runs": len(CASES) * RUNS,
               "identical": sum(1 for case in CASES if rows[case]["identical_runs"] == RUNS)}
    record = {"meta": {"runs_each": RUNS}, "order": CASES, "cases": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        print(f"{case:24} {rows[case]['result'][:80]!r} identical {rows[case]['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
