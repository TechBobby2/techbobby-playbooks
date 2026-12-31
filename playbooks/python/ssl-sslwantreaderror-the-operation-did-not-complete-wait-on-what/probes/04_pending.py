#!/usr/bin/env python3
"""Experiment C: decrypted bytes inside OpenSSL, what select() sees, and the wrong direction."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_pending.json"
DRIVER = ROOT / "sandbox" / "pending_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["rec_100", "rec_400", "rec_1000", "rec_100x2", "wrong_wait"]
RUNS = 5
VOLATILE = ("select_wait_ms", "read_wait_ms", "fill_bytes", "fill_calls", "drained_bytes",
            "resumed_bytes")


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
                                  text=True, timeout=90, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{case}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        sigs = [signature(row) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = sigs.count(sigs[0])
        for field in ("select_wait_ms", "read_wait_ms", "fill_bytes", "fill_calls"):
            values = [row[field] for row in runs if field in row]
            if values:
                first[f"{field}_runs"] = values
                first[f"{field}_median"] = round(statistics.median(values), 1)
                first[f"{field}_min"] = min(values)
                first[f"{field}_max"] = max(values)
        cells[case] = first
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical_cells": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "single_record_cases": sum(1 for case in CASES if case.startswith("rec_")
                                   and not case.endswith("x2")),
        "single_record_select_ready": sum(1 for case in CASES if case.startswith("rec_")
                                          and not case.endswith("x2")
                                          and cells[case]["select_ready_now"]),
        "two_record_select_ready": cells["rec_100x2"]["select_ready_now"],
        "pending_99": cells["rec_100"]["pending_after_first"],
        "pending_399": cells["rec_400"]["pending_after_first"],
        "pending_999": cells["rec_1000"]["pending_after_first"],
        "wait_median_ms": cells["rec_100"]["select_wait_ms_median"],
        "two_record_rest": cells["rec_100x2"]["rest_bytes"],
        "two_record_next_first": cells["rec_100x2"]["next_first"],
        "two_record_next_second": cells["rec_100x2"]["next_second"],
        "two_record_next_calls": cells["rec_100x2"]["next_recv_calls"],
        "single_next_calls": cells["rec_100"]["next_recv_calls"],
        "wrong_wait_fill_min": cells["wrong_wait"]["fill_bytes_min"],
        "wrong_wait_fill_max": cells["wrong_wait"]["fill_bytes_max"],
        "wrong_wait_fill_median": cells["wrong_wait"]["fill_bytes_median"],
        "wrong_wait_read_wait_ms": cells["wrong_wait"]["read_wait_ms_median"],
        "wrong_wait_resumed": cells["wrong_wait"]["resumed_bytes"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:14} {signature(cell)[:160]} identical {cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
