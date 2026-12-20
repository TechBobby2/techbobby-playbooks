"""Run the cells and write results/02_cells.json.

    python3 probes/02_cells.py              # every cell, 7 runs each
    python3 probes/02_cells.py retry tls    # only the named groups, merged into the record
"""
from __future__ import annotations

import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from cells import CELLS  # noqa: E402
from curlcase import ensure_cert, run_cell  # noqa: E402

OUT = HERE.parent / "results" / "02_cells.json"
RUNS = 7


def main() -> None:
    ensure_cert()
    wanted = set(sys.argv[1:])
    record = {"runs_each": RUNS, "cells": {}}
    if OUT.exists():
        record = json.loads(OUT.read_text(encoding="utf-8"))
    for spec in CELLS:
        if wanted and spec["group"] not in wanted:
            continue
        cell = run_cell(spec, RUNS)
        record["cells"][spec["name"]] = cell
        summary = cell["summary"]
        extra = ""
        if "conns" in summary:
            extra += f" conns={summary['conns']['median']}"
        if "conn_gaps_ms" in summary:
            extra += f" gaps={summary['conn_gaps_ms']}"
        print(f"{spec['name']:<30} exit={summary['exit']:>3} "
              f"stable={summary['stable']!s:<5} "
              f"med={summary['duration_ms']['median']:>8.1f}ms "
              f"lines={summary['stderr_lines']}{extra} | {summary['message'][:70]}")
    record["runs_each"] = RUNS
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    total = sum(len(cell["runs"]) for cell in record["cells"].values())
    print(f"\n{len(record['cells'])} cells, {total} runs -> {OUT}")


if __name__ == "__main__":
    main()
