#!/usr/bin/env python3
"""Edge cases around the loop slot, fifteen cases five times each in fresh interpreters."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_edges.json"
DRIVER = ROOT / "sandbox" / "edges_driver.py"

CASES = ["hierarchy_requests", "hierarchy_httpx", "hierarchy_aiohttp", "hierarchy_urllib",
         "requests_cause_chain", "curl_fail_http407", "curl_wrong_user_https",
         "407_without_challenge", "origin_401_through_proxy", "proxy_url_without_scheme",
         "socks_without_pysocks", "getproxies_scan", "manual_proxy_authorization",
         "urllib_handler_preemptive", "httpx_trust_env_off"]
RUNS = 5


def main() -> None:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/tmp"),
           "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    cells = {}
    total = 0
    for name in CASES:
        results = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, str(DRIVER), name], capture_output=True,
                                  text=True, timeout=60, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{name}: exit {done.returncode} {done.stderr[-400:]}")
            results.append(json.loads(done.stdout.strip().splitlines()[-1])["result"])
        total += len(results)
        cells[name] = {"result": results[0], "identical_runs": results.count(results[0])}
    summary = {
        "cases": len(CASES), "runs_each": RUNS, "total_runs": total,
        "identical": sum(1 for name in CASES if cells[name]["identical_runs"] == RUNS),
    }
    record = {"meta": {"runs_each": RUNS, "cases": CASES}, "order": CASES,
              "cells": cells, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in CASES:
        cell = cells[name]
        print(f"{name:26} {cell['identical_runs']}/{RUNS}  {cell['result']}")


if __name__ == "__main__":
    main()
