#!/usr/bin/env python3
"""Experiment C: four threads race on the same 200 keys; four write shapes, 5 runs each."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_race.json"
DRIVER = ROOT / "sandbox" / "race_driver.py"
METHODS = ["check_then_insert", "insert_then_update", "insert_or_ignore", "upsert"]
RUNS = 5


def stats(values: list[float]) -> dict:
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def main() -> None:
    cells: dict[str, dict] = {}
    for method in METHODS:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), method], capture_output=True,
                                  text=True, timeout=120,
                                  env={"PATH": "/usr/bin:/bin",
                                       "PYTHONDONTWRITEBYTECODE": "1"})
            if done.returncode != 0:
                raise SystemExit(f"{method}: {done.stderr[-300:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        cells[method] = {
            "runs": runs,
            "uncaught": stats([row["uncaught"] for row in runs]),
            "integrity": stats([row["integrity"] for row in runs]),
            "ignored": stats([row["ignored"] for row in runs]),
            "locked": stats([row["locked"] for row in runs]),
            "rows": stats([row["rows"] for row in runs]),
            "elapsed_ms": stats([row["elapsed_ms"] for row in runs]),
        }
    first = cells[METHODS[0]]["runs"][0]
    summary = {
        "methods": len(METHODS), "runs_each": RUNS, "total_runs": len(METHODS) * RUNS,
        "threads": first["threads"], "iterations": first["iterations"],
        "attempts": first["attempts"],
        "check_uncaught_median": cells["check_then_insert"]["uncaught"]["median"],
        "check_uncaught_min": cells["check_then_insert"]["uncaught"]["min"],
        "check_uncaught_max": cells["check_then_insert"]["uncaught"]["max"],
        "check_locked_total": int(sum(row["locked"] for row in
                                      cells["check_then_insert"]["runs"])),
        "insert_update_integrity_median": cells["insert_then_update"]["integrity"]["median"],
        "insert_update_uncaught_median": cells["insert_then_update"]["uncaught"]["median"],
        "insert_ignore_ignored_median": cells["insert_or_ignore"]["ignored"]["median"],
        "upsert_uncaught_median": cells["upsert"]["uncaught"]["median"],
        "rows_median": cells["upsert"]["rows"]["median"],
        "all_rows_equal": all(cells[m]["rows"]["min"] == cells[m]["rows"]["max"]
                              for m in METHODS),
        "no_locked_errors": all(row["locked"] == 0 for m in METHODS
                                for row in cells[m]["runs"]),
    }
    record = {"meta": {"runs_each": RUNS, "methods": METHODS,
                       "threads": first["threads"], "iterations": first["iterations"],
                       "attempts": first["attempts"]},
              "order": METHODS, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for method in METHODS:
        cell = cells[method]
        print(f"{method:20} uncaught={cell['uncaught']} ignored={cell['ignored']} "
              f"rows={cell['rows']} ms={cell['elapsed_ms']}")


if __name__ == "__main__":
    main()
