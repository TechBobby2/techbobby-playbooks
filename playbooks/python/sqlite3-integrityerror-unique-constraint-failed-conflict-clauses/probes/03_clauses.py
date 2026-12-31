#!/usr/bin/env python3
"""Experiment B: eight conflict clauses, each run 5 times in a fresh interpreter."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_clauses.json"
DRIVER = ROOT / "sandbox" / "clause_driver.py"
CLAUSES = ["default_abort", "abort", "rollback", "fail", "ignore", "replace",
           "upsert_update", "upsert_nothing"]
RUNS = 5


def main() -> None:
    cells: dict[str, dict] = {}
    total_runs = 0
    for clause in CLAUSES:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), clause], capture_output=True,
                                  text=True, timeout=60,
                                  env={"PATH": "/usr/bin:/bin",
                                       "PYTHONDONTWRITEBYTECODE": "1"})
            if done.returncode != 0:
                raise SystemExit(f"{clause}: {done.stderr[-300:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total_runs += len(runs)
        keys = [json.dumps(row, sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        cells[clause] = first
    summary = {
        "clauses": len(CLAUSES), "runs_each": RUNS, "total_runs": total_runs,
        "identical_cells": sum(1 for clause in CLAUSES
                               if cells[clause]["identical_runs"] == RUNS),
        "raised": sum(1 for clause in CLAUSES if cells[clause]["raised"]),
        "no_exception": sum(1 for clause in CLAUSES if not cells[clause]["raised"]),
        "tx_ended_with_rollback": cells["rollback"]["tx_in_transaction_after"] is False,
        "tx_kept_after_abort": cells["default_abort"]["tx_in_transaction_after"] is True,
        "replace_id_after": cells["replace"]["id_after"],
        "upsert_id_after": cells["upsert_update"]["id_after"],
        "replace_recursive_ops": [row[0] for row in cells["replace"]["recursive_audit"]],
        "replace_default_ops": [row[0] for row in cells["replace"]["audit"]],
    }
    record = {"meta": {"runs_each": RUNS, "clauses": CLAUSES},
              "order": CLAUSES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for clause in CLAUSES:
        cell = cells[clause]
        print(f"{clause:15} raised={cell['raised']!s:5} rows={cell['rows_after']} "
              f"id={cell['id_after']} name={cell['name_after']:5} audit={cell['audit']} "
              f"multi={cell['multi_emails']} tx={cell['tx_in_transaction_after']} "
              f"identical {cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
