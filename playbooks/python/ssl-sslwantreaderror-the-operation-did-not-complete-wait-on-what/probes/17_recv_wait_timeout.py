#!/usr/bin/env python3
"""recv_wait() keeps one deadline across a slow record: 0.3 s, not the whole 6.4 s drip."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "17_recv_wait_timeout.json"
DRIVER = ROOT / "sandbox" / "slow_stream_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["deadline", "reset"]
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
        keys = [json.dumps({k: v for k, v in row.items()
                            if k not in ("elapsed_ms", "result")},
                           sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        first["elapsed_ms_runs"] = [row["elapsed_ms"] for row in runs]
        first["elapsed_ms_median"] = sorted(first["elapsed_ms_runs"])[RUNS // 2]
        first["ok_runs"] = sum(1 for row in runs
                               if row["outcome"] == first["outcome"]
                               and row["bytes_returned"] == first["bytes_returned"])
        cells[case] = first
    deadline = cells["deadline"]
    reset = cells["reset"]
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "ok_runs": sum(1 for case in CASES if cells[case]["ok_runs"] == RUNS),
        "record_bytes": deadline["record_bytes"], "payload": deadline["payload"],
        "drip_ms": deadline["drip_ms"], "timeout_ms": int(deadline["timeout_s"] * 1000),
        "deadline_outcome": deadline["outcome"],
        "deadline_elapsed_ms_median": deadline["elapsed_ms_median"],
        "deadline_elapsed_ms_min": min(deadline["elapsed_ms_runs"]),
        "deadline_elapsed_ms_max": max(deadline["elapsed_ms_runs"]),
        "reset_outcome": reset["outcome"],
        "reset_bytes_returned": reset["bytes_returned"],
        "reset_elapsed_ms_median": reset["elapsed_ms_median"],
        "reset_elapsed_ms_min": min(reset["elapsed_ms_runs"]),
        "reset_elapsed_ms_max": max(reset["elapsed_ms_runs"]),
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:10} {cell['result']:55} identical {cell['identical_runs']}/{RUNS} "
              f"ok {cell['ok_runs']}/{RUNS} ms {cell['elapsed_ms_runs']}")


if __name__ == "__main__":
    main()
