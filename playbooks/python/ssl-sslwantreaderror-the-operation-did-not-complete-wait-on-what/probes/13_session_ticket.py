#!/usr/bin/env python3
"""TLS 1.3 session tickets: select() readable with no application data, recv() SSLWantReadError."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "13_session_ticket.json"
DRIVER = ROOT / "sandbox" / "ticket_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["tls13", "tls13_no_tickets", "tls12"]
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
        first["ok_runs"] = sum(1 for row in runs
                               if row["direct_recv"] == "SSLWantReadError" and row["app_data_ok"])
        first["idle_wait_ms_runs"] = [row["idle_wait_ms"] for row in runs]
        cells[case] = first
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "ok_runs": sum(1 for case in CASES if cells[case]["ok_runs"] == RUNS),
        "tls13_ticket_events": cells["tls13"]["ticket_events"],
        "tls13_readable_now": cells["tls13"]["readable_now"],
        "tls13_server_num_tickets": cells["tls13"]["server_num_tickets"],
        "tls13_no_tickets_ticket_events": cells["tls13_no_tickets"]["ticket_events"],
        "tls13_no_tickets_readable_now": cells["tls13_no_tickets"]["readable_now"],
        "tls13_no_tickets_server_num_tickets": cells["tls13_no_tickets"]["server_num_tickets"],
        "tls12_ticket_events": cells["tls12"]["ticket_events"],
        "tls12_readable_now": cells["tls12"]["readable_now"],
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        print(f"{case:18} {cell['result']} identical {cell['identical_runs']}/{RUNS} "
              f"idle_ms {cell['idle_wait_ms_runs']}")


if __name__ == "__main__":
    main()
