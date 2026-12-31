#!/usr/bin/env python3
"""Experiment A: one handshake per scenario, five fresh interpreters each."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_handshake.json"
DRIVER = ROOT / "sandbox" / "handshake_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

CASES = ["tls13", "tls12", "blocking_tls13", "blocking_tls12"]
RUNS = 5


def signature(row: dict) -> str:
    return json.dumps({side: {key: row[side][key] for key in
                              ("steps", "want_read", "want_write", "done", "version", "cipher")}
                       for side in ("client", "server")}, sort_keys=True)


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
        first = runs[0]
        ms_runs = [row[side]["ms"] for row in runs for side in ("client", "server")]
        cells[case] = {
            "client": first["client"], "server": first["server"],
            "identical_runs": sigs.count(sigs[0]),
            "ms_runs": [round(value, 3) for value in ms_runs],
            "ms_median": round(statistics.median(ms_runs), 3),
            "ms_min": round(min(ms_runs), 3), "ms_max": round(max(ms_runs), 3),
        }
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical_cells": sum(1 for case in CASES if cells[case]["identical_runs"] == RUNS),
        "tls13_client_want_read": cells["tls13"]["client"]["want_read"],
        "tls13_client_want_write": cells["tls13"]["client"]["want_write"],
        "tls13_server_want_read": cells["tls13"]["server"]["want_read"],
        "tls13_server_want_write": cells["tls13"]["server"]["want_write"],
        "tls12_client_want_read": cells["tls12"]["client"]["want_read"],
        "tls12_client_want_write": cells["tls12"]["client"]["want_write"],
        "tls12_server_want_read": cells["tls12"]["server"]["want_read"],
        "tls12_server_want_write": cells["tls12"]["server"]["want_write"],
        "blocking_want_read_total": sum(cells[case][side]["want_read"]
                                       for case in ("blocking_tls13", "blocking_tls12")
                                       for side in ("client", "server")),
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for case in CASES:
        cell = cells[case]
        for side in ("client", "server"):
            row = cell[side]
            print(f"{case:15} {side:6} steps={','.join(row['steps']):34} "
                  f"R={row['want_read']} W={row['want_write']} {row['version']} "
                  f"{row['cipher']} identical {cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
