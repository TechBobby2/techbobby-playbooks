#!/usr/bin/env python3
"""After SSLWantWriteError, a same-length retry with different bytes sends the OLD bytes."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "14_retry_content.json"
DRIVER = ROOT / "sandbox" / "retry_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["short_buffer", "same_length_new", "longer_buffer", "same_exact"]
RUNS = 5


def main() -> None:
    cert, key = ensure_cert(ROOT / "cert")
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
           "TLS_CERT": str(cert), "TLS_KEY": str(key)}
    cells = {}
    total = 0
    for case in CASES:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), case], capture_output=True,
                                  text=True, timeout=60, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{case}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        keys = [json.dumps(row, sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        cells[case] = first
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "fill_bytes": cells["same_length_new"]["fill_bytes"],
        "fill_calls": cells["same_length_new"]["fill_calls"],
        "short_raised": cells["short_buffer"]["retry_raised"],
        "short_errno": cells["short_buffer"]["retry_errno"],
        "short_message": cells["short_buffer"]["retry_message"],
        "short_tail_bytes": cells["short_buffer"]["tail_bytes"],
        "same_length_return": cells["same_length_new"]["retry_return"],
        "same_length_old": cells["same_length_new"]["tail_old_bytes"],
        "same_length_new": cells["same_length_new"]["tail_new_bytes"],
        "longer_return": cells["longer_buffer"]["retry_return"],
        "longer_old": cells["longer_buffer"]["tail_old_bytes"],
        "longer_new": cells["longer_buffer"]["tail_new_bytes"],
        "longer_head_on_wire": cells["longer_buffer"]["new_head_on_wire"],
        "exact_return": cells["same_exact"]["retry_return"],
        "exact_old": cells["same_exact"]["tail_old_bytes"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:16} {cell['result']:60} identical {cell['identical_runs']}/{RUNS} "
              f"raise={cell['retry_message']!r}")


if __name__ == "__main__":
    main()
