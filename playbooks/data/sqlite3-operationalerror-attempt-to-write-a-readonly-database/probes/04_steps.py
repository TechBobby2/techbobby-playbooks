"""Where each of the 26 states fails first, and which states still read after the refusal.

    python3 probes/04_steps.py      # reads results/02_matrix.json -> results/04_steps.json
"""
from __future__ import annotations

import json
import pathlib

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def main() -> None:
    matrix = json.loads((RESULTS / "02_matrix.json").read_text(encoding="utf-8"))
    cells = matrix["cells"]
    out_cells = {}
    summary = {"connect": 0, "read": 0, "write": 0, "none": 0}
    read_survives = []
    for key, cell in cells.items():
        read = cell.get("read")
        write = cell.get("write")
        first = cell["first_failure"]
        summary[first] += 1
        row = {"first_failure": first, "read_ok": None if read is None else read["ok"],
               "read_rows": read.get("value") if read and read.get("ok") else None,
               "write_ok": None if write is None else write["ok"],
               "write_code": None if not write or write.get("ok")
               else write.get("sqlite_errorname")}
        out_cells[key] = row
        if read and read.get("ok") and write is not None and not write.get("ok"):
            read_survives.append(key)
    payload = {"meta": {"conditions": len(cells)},
               "summary": summary, "cells": out_cells,
               "read_survives": read_survives,
               "read_survives_count": len(read_survives)}
    out = RESULTS / "04_steps.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("first failure:", summary)
    print(f"read survives a refused write: {len(read_survives)} conditions")


if __name__ == "__main__":
    main()
