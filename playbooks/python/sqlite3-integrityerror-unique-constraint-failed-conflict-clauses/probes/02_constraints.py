#!/usr/bin/env python3
"""Experiment A: 16 constraint definitions, each attempted 5 times in a fresh interpreter."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_constraints.json"
DRIVER = ROOT / "sandbox" / "constraint_driver.py"
CASES = ["pk_integer", "pk_text", "unique_col", "unique_composite", "unique_null",
         "unique_null_composite", "unique_binary", "collate_nocase", "partial_unique",
         "partial_inactive", "expr_index", "not_null", "check", "foreign_key",
         "without_rowid", "trigger_raise"]
RUNS = 5


def run_case(case: str) -> list[dict]:
    runs = []
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True,
                              text=True, timeout=60,
                              env={"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"})
        if done.returncode != 0:
            raise SystemExit(f"{case}: driver exit {done.returncode} {done.stderr[-300:]}")
        runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
    return runs


def main() -> None:
    cells: dict[str, dict] = {}
    total_runs = 0
    for case in CASES:
        runs = run_case(case)
        total_runs += len(runs)
        keys = [json.dumps(row, sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        cells[case] = first
    raised = sum(1 for case in CASES if cells[case]["raised"])
    allowed = sum(1 for case in CASES if not cells[case]["raised"])
    codes: dict[str, int] = {}
    for case in CASES:
        name = cells[case]["name"]
        if name:
            codes[name] = codes.get(name, 0) + 1
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total_runs,
        "raised": raised, "allowed": allowed,
        "identical_cells": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "distinct_codes": len(codes),
        "error_names": codes,
        "title_message_cases": sum(1 for case in CASES
                                   if (cells[case]["message"] or "").startswith(
                                       "UNIQUE constraint failed")),
        "other_message_cases": sum(1 for case in CASES
                                   if cells[case]["raised"]
                                   and not (cells[case]["message"] or "").startswith(
                                       "UNIQUE constraint failed")),
    }
    record = {"meta": {"runs_each": RUNS, "cases": len(CASES)},
              "order": CASES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:22} raised={cell['raised']!s:5} {str(cell['name'] or ''):28} "
              f"{cell['message'] or 'rows=' + str(cell['rows_after']):48} "
              f"identical {cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
