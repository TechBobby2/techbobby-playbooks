#!/usr/bin/env python3
"""The other direction: select() says readable while only part of a TLS record arrived."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "12_partial_record.json"
DRIVER = ROOT / "sandbox" / "partial_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

RUNS = 5


def main() -> None:
    cert, key = ensure_cert(ROOT / "cert")
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
           "TLS_CERT": str(cert), "TLS_KEY": str(key)}
    runs = []
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, str(DRIVER)], capture_output=True, text=True,
                              timeout=60, env=env, cwd=str(ROOT / "sandbox"))
        if done.returncode != 0:
            raise SystemExit(f"partial record: exit {done.returncode} {done.stderr[-500:]}")
        runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
    first = runs[0]
    keys = [json.dumps({k: v for k, v in row.items() if k != "case"}, sort_keys=True)
            for row in runs]
    record = {
        "meta": {"runs_each": RUNS, "case": "partial_record"},
        "cells": {"partial_record": {
            **first,
            "identical_runs": keys.count(keys[0]),
            "runs_ok": sum(1 for row in runs if row["select_ready"]
                           and row["first"] == "SSLWantReadError"
                           and row["after_bytes"] == row["payload"]),
        }},
        "runs": runs,
        "summary": {
            "runs_each": RUNS,
            "total_runs": len(runs),
            "identical": keys.count(keys[0]),
            "ok_runs": sum(1 for row in runs if row["select_ready"]
                           and row["first"] == "SSLWantReadError"
                           and row["after_bytes"] == row["payload"]),
            "record_bytes": first["record_bytes"],
            "held_bytes": first["held_bytes"],
            "rest_bytes": first["rest_bytes"],
            "payload": first["payload"],
            "select_ready": first["select_ready"],
            "first": first["first"],
            "after_bytes": first["after_bytes"],
            "result": first["result"],
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["summary"], indent=1))
    if record["summary"]["identical"] != RUNS or record["summary"]["ok_runs"] != RUNS:
        raise SystemExit("the partial-record run did not repeat")


if __name__ == "__main__":
    main()
