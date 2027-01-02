#!/usr/bin/env python3
"""Experiment B: one connection with check_same_thread=False shared by two threads."""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_shared.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402
from shared_driver import CASES  # noqa: E402

RUNS = 5


def main() -> None:
    cells = {}
    for case in CASES:
        runs = []
        for _ in range(RUNS):
            payload = run_driver("shared_driver.py", case, timeout=30)
            runs.append(payload["result"])
        keys = [json.dumps(run, sort_keys=True, ensure_ascii=False) for run in runs]
        cells[case] = {"result": runs[0], "identical_runs": keys.count(keys[0])}
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": len(CASES) * RUNS,
        "identical_cases": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
    }
    record = {"meta": {"runs_each": RUNS}, "order": CASES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        print(f"{case:24} {cells[case]['identical_runs']}/{RUNS} {cells[case]['result']}")


if __name__ == "__main__":
    main()
