#!/usr/bin/env python3
"""TLS 1.3 session tickets: 2 want-read events right after the handshake, 1 after 50 ms."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "18_ticket_timing.json"
DRIVER = ROOT / "sandbox" / "ticket_timing_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["immediate", "after_50ms"]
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
        keys = [json.dumps({k: v for k, v in row.items() if k != "idle_wait_ms"},
                           sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        first["idle_wait_ms_runs"] = [row["idle_wait_ms"] for row in runs]
        first["ok_runs"] = sum(1 for row in runs
                               if row["direct_recv"] == "SSLWantReadError" and row["app_data_ok"])
        cells[case] = first
    immediate = cells["immediate"]
    delayed = cells["after_50ms"]
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "ok_runs": sum(1 for case in CASES if cells[case]["ok_runs"] == RUNS),
        "immediate_delay_ms": immediate["delay_ms"],
        "immediate_ticket_events": immediate["ticket_events"],
        "immediate_readable_now": immediate["readable_now"],
        "after_50ms_delay_ms": delayed["delay_ms"],
        "after_50ms_ticket_events": delayed["ticket_events"],
        "after_50ms_readable_now": delayed["readable_now"],
        "server_num_tickets": immediate["server_num_tickets"],
        "idle_wait_ms": immediate["idle_wait_ms"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:12} {cell['result']:75} identical {cell['identical_runs']}/{RUNS} "
              f"idle {cell['idle_wait_ms_runs']}")


if __name__ == "__main__":
    main()
