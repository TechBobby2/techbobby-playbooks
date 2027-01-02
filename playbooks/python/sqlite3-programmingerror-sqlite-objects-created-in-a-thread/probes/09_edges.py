#!/usr/bin/env python3
"""Edge cases around the thread guard, five runs each in a fresh child interpreter."""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_edges.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402
from edges_driver import CASES  # noqa: E402

RUNS = 5


def main() -> None:
    cells = {}
    for case in CASES:
        runs = [run_driver("edges_driver.py", case, timeout=60)["result"] for _ in range(RUNS)]
        cells[case] = {"result": runs[0], "identical_runs": runs.count(runs[0])}
    summary = {"cases": len(CASES), "runs_each": RUNS, "total_runs": len(CASES) * RUNS,
               "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS)}
    record = {"meta": {"runs_each": RUNS}, "order": CASES, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        print(f"{case:34} {cells[case]['identical_runs']}/{RUNS} {cells[case]['result']}")


if __name__ == "__main__":
    main()
