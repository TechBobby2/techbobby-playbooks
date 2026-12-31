#!/usr/bin/env python3
"""One 500 ms wait: CPU time of a busy recv() loop against select.select and PollSelector."""
from __future__ import annotations

import json
import pathlib
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "15_wait_cost.json"
DRIVER = ROOT / "sandbox" / "wait_cost_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))
from mkcert import ensure_cert  # noqa: E402

METHODS = ["busy_recv", "select_select", "PollSelector"]
REPS = 5
WAIT_S = 0.5


def main() -> None:
    cert, key = ensure_cert(ROOT / "cert")
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1",
           "TLS_CERT": str(cert), "TLS_KEY": str(key)}
    rows = {}
    total = 0
    for method in METHODS:
        runs = []
        for _ in range(REPS):
            done = subprocess.run([sys.executable, str(DRIVER), method, str(WAIT_S)],
                                  capture_output=True, text=True, timeout=60, env=env,
                                  cwd=str(ROOT / "sandbox"))
            if done.returncode != 0:
                raise SystemExit(f"{method}: exit {done.returncode} {done.stderr[-400:]}")
            runs.append(json.loads(done.stdout.strip().splitlines()[-1]))
        total += len(runs)
        wall = [row["wall_ms"] for row in runs]
        cpu = [row["cpu_ms"] for row in runs]
        calls = [row["calls"] for row in runs]
        rows[method] = {
            "calls_median": int(round(statistics.median(calls))),
            "calls_min": min(calls), "calls_max": max(calls),
            "exceptions_median": int(round(statistics.median([row["exceptions"] for row in runs]))),
            "wall_ms_median": round(statistics.median(wall), 1),
            "wall_ms_min": round(min(wall), 1), "wall_ms_max": round(max(wall), 1),
            "cpu_ms_median": round(statistics.median(cpu), 3),
            "cpu_ms_min": round(min(cpu), 3), "cpu_ms_max": round(max(cpu), 3),
            "readable_any": any(row["readable"] for row in runs),
            "tickets_drained_median": int(round(statistics.median(
                [row["tickets_drained"] for row in runs]))),
            "wall_ms_runs": wall, "cpu_ms_runs": cpu, "calls_runs": calls,
        }
    summary = {
        "methods": len(METHODS), "reps": REPS, "total_runs": total,
        "wait_ms": int(round(WAIT_S * 1000)),
        "busy_recv_calls_median": rows["busy_recv"]["calls_median"],
        "busy_recv_cpu_ms_median": rows["busy_recv"]["cpu_ms_median"],
        "busy_recv_cpu_ms_min": rows["busy_recv"]["cpu_ms_min"],
        "busy_recv_cpu_ms_max": rows["busy_recv"]["cpu_ms_max"],
        "select_select_cpu_ms_median": rows["select_select"]["cpu_ms_median"],
        "select_select_cpu_ms_min": rows["select_select"]["cpu_ms_min"],
        "select_select_cpu_ms_max": rows["select_select"]["cpu_ms_max"],
        "poll_cpu_ms_median": rows["PollSelector"]["cpu_ms_median"],
        "poll_cpu_ms_min": rows["PollSelector"]["cpu_ms_min"],
        "poll_cpu_ms_max": rows["PollSelector"]["cpu_ms_max"],
        "all_readable_false": not any(rows[m]["readable_any"] for m in METHODS),
    }
    record = {"meta": {"reps": REPS, "methods": METHODS, "wait_s": WAIT_S},
              "order": METHODS, "rows": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for method in METHODS:
        row = rows[method]
        print(f"{method:14} calls={row['calls_median']} wall={row['wall_ms_median']} ms "
              f"cpu={row['cpu_ms_median']} ms ({row['cpu_ms_min']}-{row['cpu_ms_max']}) "
              f"readable={row['readable_any']}")


if __name__ == "__main__":
    main()
