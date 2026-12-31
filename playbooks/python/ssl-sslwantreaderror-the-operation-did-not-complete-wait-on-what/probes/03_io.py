#!/usr/bin/env python3
"""Experiment B: what recv(), send() and unwrap() do in non-blocking mode, five runs each."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_io.json"
DRIVER = ROOT / "sandbox" / "io_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["recv_no_data", "recv_timeout_zero", "recv_timeout_50ms", "send_fill",
         "recv_close_notify", "recv_abrupt_eof", "recv_abrupt_eof_strict",
         "unwrap_no_close_notify"]
RUNS = 5
VOLATILE = ("elapsed_ms", "bytes_sent", "calls")


def signature(row: dict) -> str:
    return json.dumps({key: value for key, value in row.items() if key not in VOLATILE},
                      sort_keys=True)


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
        sigs = [signature(row) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = sigs.count(sigs[0])
        for field in VOLATILE:
            values = [row[field] for row in runs if field in row]
            if values:
                first[f"{field}_runs"] = values
                first[f"{field}_median"] = round(statistics.median(values), 1)
                first[f"{field}_min"] = min(values)
                first[f"{field}_max"] = max(values)
        cells[case] = first
    def raised_names(case: str) -> list[str]:
        cell = cells[case]
        names = [cell["raised"]] if cell.get("raised") else []
        first = cell.get("first")
        if isinstance(first, dict) and first.get("raised"):
            names.append(first["raised"])
        return names

    all_raised = [name for case in CASES for name in raised_names(case)]
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical_cells": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "raised_cases": sum(1 for case in CASES if raised_names(case)),
        "want_read_cases": all_raised.count("SSLWantReadError"),
        "want_write_cases": all_raised.count("SSLWantWriteError"),
        "timeout_cases": all_raised.count("TimeoutError"),
        "eof_raised_cases": all_raised.count("SSLEOFError"),
        "returned_cases": sum(1 for case in CASES if not raised_names(case)),
        "eof_cases": sum(1 for case in CASES if cells[case].get("eof")),
        "send_fill_median": cells["send_fill"]["bytes_sent_median"],
        "send_fill_min": cells["send_fill"]["bytes_sent_min"],
        "send_fill_max": cells["send_fill"]["bytes_sent_max"],
        "timeout_50ms_median": cells["recv_timeout_50ms"]["elapsed_ms_median"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:24} {signature(cell)[:150]} identical {cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
