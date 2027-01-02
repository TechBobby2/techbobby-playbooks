#!/usr/bin/env python3
"""Experiment A: every sqlite3 operation called from a foreign thread, five runs each."""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_ops.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from lab import run_driver  # noqa: E402
from op_driver import OPS  # noqa: E402

RUNS = 5


def main() -> None:
    cells = {}
    for op in OPS:
        runs = [run_driver("op_driver.py", op)["outcome"] for _ in range(RUNS)]
        keys = [json.dumps(run, sort_keys=True, ensure_ascii=False) for run in runs]
        cells[op] = {"outcome": runs[0], "identical_runs": keys.count(keys[0])}
    raised = [op for op in OPS if cells[op]["outcome"]["kind"] == "raised"]
    allowed = [op for op in OPS if cells[op]["outcome"]["kind"] == "allowed"]
    message = next(cells[op]["outcome"]["message"] for op in raised)
    summary = {
        "cases": len(OPS), "runs_each": RUNS, "total_runs": len(OPS) * RUNS,
        "raised_cells": len(raised), "allowed_cells": len(allowed),
        "identical_cells": sum(1 for op in OPS if cells[op]["identical_runs"] == RUNS),
        "message": message,
        "raised_ops": raised, "allowed_ops": allowed,
    }
    record = {"meta": {"runs_each": RUNS}, "order": OPS, "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for op in OPS:
        outcome = cells[op]["outcome"]
        print(f"{op:24} {outcome['kind']:8} {outcome['exc_type'] or outcome['value']!r:30} "
              f"{cells[op]['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
