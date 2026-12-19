"""The UvicornWorker cadence at scale: 30 runs at --timeout 1 across ten start phases,
and 10 control runs at --timeout 2.

The five-run heartbeat cell (03_heartbeat.py) killed two of five healthy
``await asyncio.sleep(3.0)`` requests at --timeout 1. This probe repeats that request
thirty times, starting it at offsets of 0.0, 0.1 ... 0.9 s after the worker is ready
(three runs per offset), and samples the unlinked heartbeat file through /proc/<pid>/fd
every 20 ms to record how old the stamp was when WORKER TIMEOUT was logged. A second
cell repeats the request ten times at --timeout 2, one run per offset.

    python3 probes/07_uvicorn_cadence.py     # 30 + 10 runs -> results/07_uvicorn_cadence.json
"""
from __future__ import annotations

import datetime
import pathlib
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from gprobe import Server, summarize, write_result  # noqa: E402

OUT = "07_uvicorn_cadence.json"
UVICORN = "uvicorn.workers.UvicornWorker"
PATH = "/async-sleep?ms=3000"
WALL_CLOCK_FLOOR = 1e8
OFFSETS = [round(0.1 * step, 1) for step in range(10)]

# name, timeout (s), staggers of each run
CELLS = [
    ("uvicorn_async_t1_30", 1, OFFSETS * 3),
    ("uvicorn_async_t2_10", 2, OFFSETS),
]


def notify_values(samples: list[float]) -> list[float]:
    values: list[float] = []
    previous = None
    for mtime in samples:
        if mtime is None or mtime >= WALL_CLOCK_FLOOR:
            continue
        if previous is None or abs(mtime - previous) > 1e-9:
            values.append(mtime)
            previous = mtime
    return values


def run_once(timeout_s: int, stagger_s: float) -> dict:
    server = Server(timeout=timeout_s, app="asgi_app:app", worker_class=UVICORN).start()
    try:
        server.wait_ready(timeout=20)
        if stagger_s:
            time.sleep(stagger_s)
        pid = server.worker_pids()[-1]
        t0 = time.monotonic()
        result: dict = {}

        def do_request() -> None:
            result["response"] = server.get(PATH, timeout=20)
            result["done"] = time.monotonic()

        thread = threading.Thread(target=do_request)
        thread.start()
        samples: list[float | None] = []
        timeout_event = None
        deadline = t0 + 4.3
        while time.monotonic() < deadline:
            now = time.monotonic()
            samples.append(server.heartbeat_mtime(pid))
            timeout_event = server.find("WORKER TIMEOUT", after=t0)
            if timeout_event is not None:
                break
            if result.get("done") and now > result["done"] + 0.05:
                break
            time.sleep(0.02)
        thread.join(timeout=10)
        response = result.get("response") or {"status": None, "error": "NoResponse",
                                              "elapsed_ms": None}
        if timeout_event is not None and not result.get("done"):
            time.sleep(0.05)
        values = notify_values(samples)
        stale_at_timeout = None
        if timeout_event is not None and values:
            last_before = max((value for value in values if value <= timeout_event["t"]),
                              default=None)
            if last_before is not None:
                stale_at_timeout = round((timeout_event["t"] - last_before) * 1000, 1)
        return {
            "stagger_s": stagger_s,
            "pid": pid,
            "status": response.get("status"),
            "error": response.get("error"),
            "elapsed_ms": response.get("elapsed_ms"),
            "timeout_ms": None if timeout_event is None
            else round((timeout_event["t"] - t0) * 1000, 1),
            "stale_at_timeout_ms": stale_at_timeout,
            "killed": timeout_event is not None,
            "notify_total": len(values),
        }
    finally:
        server.stop()


def summarize_cell(runs: list[dict]) -> dict:
    killed = [run for run in runs if run["killed"]]
    survived = [run for run in runs if not run["killed"]]

    def col(rows: list[dict], key: str) -> list:
        return [row[key] for row in rows if row.get(key) is not None]

    return {
        "runs": len(runs),
        "killed": len(killed),
        "survived": len(survived),
        "kill_pct": round(len(killed) / len(runs) * 100, 1) if runs else None,
        "statuses": sorted({str(run.get("status")) for run in runs}),
        "errors": sorted({str(run.get("error")) for run in runs}),
        "timeout_ms": summarize(col(killed, "timeout_ms")),
        "stale_at_timeout_ms": summarize(col(killed, "stale_at_timeout_ms")),
        "elapsed_ms": summarize(col(runs, "elapsed_ms")),
        "killer_staggers": [run["stagger_s"] for run in killed],
    }


def main() -> None:
    cells = {}
    for name, timeout_s, staggers in CELLS:
        runs = []
        for index, stagger_s in enumerate(staggers, start=1):
            run = run_once(timeout_s, stagger_s)
            runs.append(run)
            print(f"{name} run {index}/{len(staggers)}: stagger={stagger_s} status={run['status']} "
                  f"error={run['error']} elapsed={run['elapsed_ms']} timeout={run['timeout_ms']} "
                  f"stale={run['stale_at_timeout_ms']}")
        summary = summarize_cell(runs)
        cells[name] = {"spec": {"timeout_s": timeout_s, "app": "asgi_app:app",
                                "worker_class": UVICORN, "path": PATH,
                                "staggers_s": staggers},
                       "runs": runs, "summary": summary}
        print("  ->", {key: summary[key] for key in ("killed", "survived", "kill_pct",
                                                     "statuses", "errors")})
        print("  -> timeout_ms", summary["timeout_ms"])
        print("  -> stale_at_timeout_ms", summary["stale_at_timeout_ms"])
    record = {"probe": "uvicorn notify cadence at scale", "written":
              datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "runs_each": {name: len(cell["runs"]) for name, cell in cells.items()},
              "cells": cells}
    write_result(OUT, record)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
