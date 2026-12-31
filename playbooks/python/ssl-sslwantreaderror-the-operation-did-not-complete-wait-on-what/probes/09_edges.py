#!/usr/bin/env python3
"""Twenty edge cases of the SSLWantReadError family, five fresh interpreters each."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_edges.json"
DRIVER = ROOT / "sandbox" / "edge_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = [
    "hierarchy", "errno_codes", "handshake_message", "recv_message", "send_message",
    "unwrap_message", "wrap_true_nonblocking", "caught_as_ssl_error", "not_blocking_io",
    "timeout_zero_wantread", "timeout_50ms_timeout", "write_timeout_50ms",
    "handshake_timeout_50ms", "ragged_eof_default", "ragged_eof_strict",
    "close_notify_twice", "recv_into_wantread", "pending_after_recv1",
    "unwrap_after_close_notify", "different_length_retry",
]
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
                                  text=True, timeout=90, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{case}: exit {done.returncode} {done.stderr[-500:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        keys = [row["result"] for row in runs]
        cell = {"result": runs[0]["result"], "identical_runs": keys.count(keys[0])}
        if "elapsed_ms" in runs[0]:
            values = [row["elapsed_ms"] for row in runs]
            cell["elapsed_ms_median"] = round(statistics.median(values), 1)
            cell["elapsed_ms_min"] = min(values)
            cell["elapsed_ms_max"] = max(values)
        cells[case] = cell
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "timeout_median_ms": cells["timeout_50ms_timeout"]["elapsed_ms_median"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        print(f"{case:26} {cells[case]['result'][:95]:95} identical {cells[case]['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
