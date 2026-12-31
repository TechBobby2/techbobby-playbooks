#!/usr/bin/env python3
"""Experiment D: what one failed recv() or one empty wait costs, five repeats each."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "05_cost.json"
DRIVER = ROOT / "sandbox" / "cost_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

METHODS = ["want_read", "select_select", "SelectSelector", "PollSelector", "EpollSelector"]
REPS = 5


def main() -> None:
    cert, key = ensure_cert(ROOT / "cert")
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
           "TLS_CERT": str(cert), "TLS_KEY": str(key)}
    rows = {}
    total = 0
    for method in METHODS:
        runs = []
        for _ in range(REPS):
            done = subprocess.run([sys.executable, str(DRIVER), method], capture_output=True,
                                  text=True, timeout=120, env=env, cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{method}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        ms_values = [row["ms"] for row in runs]
        calls = runs[0]["calls"]
        rows[method] = {
            "calls": calls, "exceptions": runs[0]["exceptions"],
            "runs_ms": ms_values,
            "median_ms": round(statistics.median(ms_values), 3),
            "min_ms": round(min(ms_values), 3), "max_ms": round(max(ms_values), 3),
            "median_us_each": round(statistics.median(ms_values) * 1000 / calls, 3),
            "min_us_each": round(min(ms_values) * 1000 / calls, 3),
            "max_us_each": round(max(ms_values) * 1000 / calls, 3),
        }
        print(f"{method:16} calls={calls} median={rows[method]['median_ms']} ms "
              f"({rows[method]['median_us_each']} us each) "
              f"range {rows[method]['min_us_each']}-{rows[method]['max_us_each']} us")
    summary = {
        "methods": len(METHODS), "reps": REPS, "total_runs": total,
        "want_read_calls": rows["want_read"]["calls"],
        "want_read_exceptions": rows["want_read"]["exceptions"],
        "want_read_median_ms": rows["want_read"]["median_ms"],
        "want_read_us_each": rows["want_read"]["median_us_each"],
        "select_us_each": rows["select_select"]["median_us_each"],
        "select_selector_us_each": rows["SelectSelector"]["median_us_each"],
        "poll_us_each": rows["PollSelector"]["median_us_each"],
        "epoll_us_each": rows["EpollSelector"]["median_us_each"],
        "select_calls": rows["select_select"]["calls"],
    }
    record = {"meta": {"reps": REPS, "methods": METHODS},
              "order": METHODS, "rows": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
