#!/usr/bin/env python3
"""After send_all() raises TimeoutError, a same-length new message sends the OLD bytes."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "16_send_timeout.json"
DRIVER = ROOT / "sandbox" / "send_timeout_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["full_length", "pending_length"]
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
                raise SystemExit(f"{case}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        keys = [json.dumps({k: v for k, v in row.items() if k != "elapsed_ms"},
                           sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        first["elapsed_ms_runs"] = [row["elapsed_ms"] for row in runs]
        cells[case] = first
    full = cells["full_length"]
    pending = cells["pending_length"]
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "capacity_bytes": full["capacity_bytes"], "fill_calls": full["fill_calls"],
        "payload_bytes": full["payload_bytes"], "timeout_ms": int(full["timeout_s"] * 1000),
        "timeout_median_ms": sorted(full["elapsed_ms_runs"])[RUNS // 2],
        "raised": full["raised"], "message": full["message"],
        "before_retry_bytes": full["before_retry_bytes"],
        "pending_bytes": full["pending_bytes"],
        "full_length": full["retry_length"], "full_return": full["retry_return"],
        "full_old_q": full["old_q_bytes"], "full_new_r": full["new_r_bytes"],
        "pending_length": pending["retry_length"], "pending_raised": pending["retry_raised"],
        "pending_errno": pending["retry_errno"],
        "pending_message": pending["retry_message"],
        "pending_old_q": pending["old_q_bytes"], "pending_new_r": pending["new_r_bytes"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:16} {cell['result']:80} identical {cell['identical_runs']}/{RUNS} "
              f"ms {cell['elapsed_ms_runs']} raise={cell['retry_message']!r}")


if __name__ == "__main__":
    main()
