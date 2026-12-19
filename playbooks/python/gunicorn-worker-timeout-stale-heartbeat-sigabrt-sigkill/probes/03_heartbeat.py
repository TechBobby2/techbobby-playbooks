"""The heartbeat file under /proc/<worker>/fd: when a worker touches it, and how stale it is
when the arbiter writes WORKER TIMEOUT.

The worker's temp file is unlinked as soon as it is opened, so it has no path. The fd stays
readable through /proc/<pid>/fd/N and its mtime can be read from there. WorkerTmp.notify()
writes time.monotonic() into that mtime, so the value is on the same clock this probe reads.

    python3 probes/03_heartbeat.py     # 5 cells x 5 runs -> results/03_heartbeat.json
"""
from __future__ import annotations

import datetime
import pathlib
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import gprobe  # noqa: E402
from gprobe import Server, summarize, write_result  # noqa: E402

RUNS = 5
OUT = "03_heartbeat.json"
WALL_CLOCK_FLOOR = 1e8   # a monotonic seconds value is far below wall-clock epoch seconds

CELLS = [
    # name, server args, request path or None, sample window (s)
    ("idle_sync_t1", dict(timeout=1), None, 2.4),
    ("idle_sync_t2", dict(timeout=2), None, 3.4),
    ("busy_sync_t1", dict(timeout=1), "/sleep?ms=3000", 3.2),
    ("busy_gthread_t1", dict(timeout=1, threads=2), "/sleep?ms=3000", 4.2),
    ("busy_uvicorn_async_t1", dict(timeout=1, app="asgi_app:app",
                                    worker_class="uvicorn.workers.UvicornWorker"),
     "/async-sleep?ms=3000", 4.2),
]


def notify_values(samples: list[tuple[float, float | None]]) -> list[float]:
    """Distinct monotonic mtime values seen in the samples (i.e. every time a worker notified)."""
    values: list[float] = []
    previous = None
    for _observed, mtime in samples:
        if mtime is None or mtime >= WALL_CLOCK_FLOOR:
            continue
        if previous is None or abs(mtime - previous) > 1e-9:
            values.append(mtime)
            previous = mtime
    return values


def run_once(server_args: dict, path: str | None, window: float) -> dict:
    server = Server(**server_args).start()
    try:
        server.wait_ready(timeout=15)
        time.sleep(0.4)   # let the worker settle into its idle notify cycle
        pid = server.worker_pids()[-1]
        result: dict = {}
        samples: list[tuple[float, float | None]] = []
        timeout_event = None
        t0 = time.monotonic()

        if path is None:
            while time.monotonic() < t0 + window:
                samples.append((time.monotonic(), server.heartbeat_mtime(pid)))
                time.sleep(0.02)
            response = None
            end = time.monotonic()
        else:
            def do_request() -> None:
                result["response"] = server.get(path, timeout=20)
                result["done"] = time.monotonic()

            thread = threading.Thread(target=do_request)
            thread.start()
            deadline = t0 + window
            while time.monotonic() < deadline:
                now = time.monotonic()
                samples.append((now, server.heartbeat_mtime(pid)))
                timeout_event = server.find("WORKER TIMEOUT", after=t0)
                if timeout_event is not None:
                    break
                if result.get("done") and now > result["done"] + 0.4:
                    break
                time.sleep(0.02)
            thread.join(timeout=10)
            response = result.get("response")
            end = timeout_event["t"] if timeout_event is not None else (
                result.get("done") or time.monotonic())

        values = notify_values(samples)
        idle = path is None
        if idle:
            gaps = [round((later - earlier) * 1000, 1)
                    for earlier, later in zip(values, values[1:])]
            accept = None
            busy_values: list[float] = []
            busy_gaps: list[float] = []
            steady = sorted(gaps[:-1]) if len(gaps) > 1 else gaps
            steady_median = gprobe.median(steady) if steady else None
        else:
            gaps = []
            accept_values = [v for v in values if -50.0 <= (v - t0) * 1000 <= 50.0]
            accept = accept_values[0] if accept_values else None
            busy_values = [v for v in values if v > t0 + 0.05 and v <= end]
            chain = ([accept] if accept is not None else []) + busy_values
            busy_gaps = [round((later - earlier) * 1000, 1)
                         for earlier, later in zip(chain, chain[1:])]
            steady_median = gprobe.median(busy_gaps) if busy_gaps else None

        stale_at_timeout = None
        if timeout_event is not None and values:
            last_before = max((value for value in values if value <= timeout_event["t"]),
                              default=None)
            if last_before is not None:
                stale_at_timeout = round((timeout_event["t"] - last_before) * 1000, 1)
        return {
            "pid": pid,
            "status": None if response is None else response["status"],
            "error": None if response is None else response["error"],
            "elapsed_ms": None if response is None else response["elapsed_ms"],
            "timeout_ms": None if timeout_event is None
            else round((timeout_event["t"] - t0) * 1000, 1),
            "notify_total": len(values),
            "idle_gaps_ms": gaps,
            "accept_notify_rel_ms": None if accept is None else round((accept - t0) * 1000, 1),
            "notify_count_while_busy": len(busy_values),
            "busy_notify_rel_ms": [round((v - t0) * 1000, 1) for v in busy_values],
            "busy_gaps_ms": busy_gaps,
            "interval_median_ms": None if steady_median is None else round(steady_median, 1),
            "stale_at_timeout_ms": stale_at_timeout,
        }
    finally:
        server.stop()


def collect(cell_runs: list[dict], key: str) -> list:
    return [run[key] for run in cell_runs if run.get(key) is not None]


def summarize_all(cell_runs: list[dict], idle: bool) -> dict:
    gaps: list[float] = []
    for run in cell_runs:
        gaps.extend(run["idle_gaps_ms"] if idle else run["busy_gaps_ms"])
    return {
        "runs": len(cell_runs),
        "statuses": sorted({str(run.get("status")) for run in cell_runs}),
        "errors": sorted({str(run.get("error")) for run in cell_runs}),
        "timeout_ms": summarize(collect(cell_runs, "timeout_ms")),
        "elapsed_ms": summarize(collect(cell_runs, "elapsed_ms")),
        "stale_at_timeout_ms": summarize(collect(cell_runs, "stale_at_timeout_ms")),
        "notify_count_while_busy": summarize(collect(cell_runs, "notify_count_while_busy")),
        "gap_ms": summarize(gaps),
        "interval_median_ms": summarize(collect(cell_runs, "interval_median_ms")),
        "accept_notify_rel_ms": summarize(collect(cell_runs, "accept_notify_rel_ms")),
    }


def main() -> None:
    cells = {}
    for name, server_args, path, window in CELLS:
        runs = []
        for index in range(RUNS):
            run = run_once(server_args, path, window)
            runs.append(run)
            print(f"{name} run {index + 1}/{RUNS}: status={run['status']} "
                  f"error={run['error']} elapsed={run['elapsed_ms']} "
                  f"timeout={run['timeout_ms']} busy={run['notify_count_while_busy']} "
                  f"interval={run['interval_median_ms']} "
                  f"stale_at_timeout={run['stale_at_timeout_ms']} "
                  f"accept={run['accept_notify_rel_ms']}")
        cells[name] = {"spec": {"server_args": server_args, "path": path,
                                "window_s": window},
                       "runs": runs, "summary": summarize_all(runs, path is None)}
        print("  ->", {k: v for k, v in cells[name]["summary"].items()
                       if k in ("gap_ms", "interval_median_ms", "stale_at_timeout_ms")})
    record = {"probe": "heartbeat file", "written":
              datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "runs_each": RUNS, "cells": cells}
    write_result(OUT, record)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
