#!/usr/bin/env python3
"""sslwant.py: every function check five times in fresh interpreters, then the echo stress."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "08_module.json"
DRIVER = ROOT / "sandbox" / "module_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CHECKS = [
    "classify_want_read", "classify_want_write", "classify_eof", "classify_timeout",
    "classify_ssl_error", "classify_os_error", "classify_other", "is_want_read",
    "is_want_write", "wait_direction_read", "wait_direction_write", "wait_direction_rejects",
    "pending_after_recv1", "readable_with_pending", "wait_for_read_timeout",
    "wait_for_read_ready", "handshake_completes", "wrap_nonblocking", "handshake_timeout",
    "recv_some_timeout", "recv_exact_reads_n", "recv_exact_eof", "recv_exact_zero_timeout",
    "unwrap_retries", "send_all_large", "send_all_timeout",
]
RUNS = 5
STRESS_RUNS = 5


def main() -> None:
    cert, key = ensure_cert(ROOT / "cert")
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
           "TLS_CERT": str(cert), "TLS_KEY": str(key)}
    cells = {}
    total = 0
    for name in CHECKS:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), name], capture_output=True,
                                  text=True, timeout=90, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{name}: exit {done.returncode} {done.stderr[-500:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        keys = [json.dumps({"ok": row["ok"],
                            "result": row["result"].split(" ms=")[0]}, sort_keys=True)
                for row in runs]
        cells[name] = {"ok": runs[0]["ok"], "result": runs[0]["result"],
                       "identical_runs": keys.count(keys[0]),
                       "runs_ok": sum(1 for row in runs if row["ok"])}
    stress_runs = []
    for _ in range(STRESS_RUNS):
        done = subprocess.run([sys.executable, str(DRIVER), "stress"], capture_output=True,
                              text=True, timeout=120, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"stress: exit {done.returncode} {done.stderr[-500:]}")
        stress_runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
    ms_values = [row["ms"] for row in stress_runs]
    summary = {
        "checks": len(CHECKS), "checks_runs_each": RUNS, "total_check_runs": total,
        "checks_ok": sum(1 for name in CHECKS if cells[name]["ok"]),
        "checks_identical": sum(1 for name in CHECKS if cells[name]["identical_runs"] == RUNS),
        "stress_runs": STRESS_RUNS,
        "stress_errors": sum(row["errors"] for row in stress_runs),
        "stress_trips": stress_runs[0]["trips"], "stress_size": stress_runs[0]["size"],
        "stress_bytes": stress_runs[0]["bytes"],
        "stress_ms_median": round(statistics.median(ms_values), 1),
        "stress_ms_min": min(ms_values), "stress_ms_max": max(ms_values),
        "stress_ms_runs": ms_values,
        "stress_echoed": [row["echoed"] for row in stress_runs],
    }
    record = {"meta": {"runs_each": RUNS, "stress_runs": STRESS_RUNS, "checks": CHECKS},
              "order": CHECKS, "cells": cells, "stress_runs": stress_runs,
              "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in CHECKS:
        cell = cells[name]
        print(f"{name:24} ok={cell['ok']!s:5} {cell['result'][:70]:70} "
              f"identical {cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
