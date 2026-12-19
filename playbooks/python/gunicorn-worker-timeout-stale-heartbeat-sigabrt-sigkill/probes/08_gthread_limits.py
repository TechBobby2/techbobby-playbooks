"""Where gthread stops helping: a C call that holds the GIL, and a full thread pool.

Two cells, five runs each, both on gthread with --threads 2 and --timeout 1:

    gthread_c_block_t1          /c-block?n=27 is one C-level regex call (sre) that holds the
                                GIL for about 3.7 s. The gthread main loop cannot run while a
                                thread holds the GIL, so its notify() stops; the arbiter sends
                                SIGABRT, which cannot run either, and SIGKILLs one tick later.
    gthread_pool_saturation_t1  two 3.0 s requests fill both threads; a third /ok request is
                                queued behind them. The main loop keeps notifying, so there is
                                no timeout, and the third request waits about 2.8 s.

    python3 probes/08_gthread_limits.py     # 2 cells x 5 runs + 3 calibration calls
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

import wsgi_app  # noqa: E402  - the C call this probe times once as a calibration

OUT = "08_gthread_limits.json"
RUNS = 5
SUBJECT = "a" * 27 + "b"
KEEP = ("WORKER TIMEOUT", "was sent SIG", "exited with code", "Worker exiting",
        "Booting worker", "Listening at", "Using worker", "Shutting down", "Reason:",
        "Handling signal", "Error handling request")


def first_event(events: list[dict], needle: str, after: float = 0.0) -> dict | None:
    for event in events:
        if event["t"] >= after and needle in event["line"]:
            return event
    return None


def rel(event: dict | None, t0: float) -> float | None:
    return None if event is None else round((event["t"] - t0) * 1000, 1)


def value_lines(events: list[dict], t0: float) -> list[dict]:
    return [{"ms": round((event["t"] - t0) * 1000, 1), "line": event["line"]}
            for event in events if any(key in event["line"] for key in KEEP)]


def cell_c_block() -> dict:
    server = Server(timeout=1, threads=2).start()
    try:
        server.wait_ready(timeout=20)
        time.sleep(0.2)
        pid_before = server.worker_pids()[-1]
        response: dict = {}

        def do_request() -> None:
            response.update(server.get("/c-block?n=27", timeout=15))
            response["done_at"] = time.monotonic()

        t0 = time.monotonic()
        thread = threading.Thread(target=do_request)
        thread.start()
        samples: list[float | None] = []
        timeout_event = None
        while time.monotonic() < t0 + 5.0:
            now = time.monotonic()
            samples.append(server.heartbeat_mtime(pid_before))
            timeout_event = first_event(server.snapshot(), "WORKER TIMEOUT", t0)
            if timeout_event is not None:
                break
            if response.get("done_at") and now > response["done_at"] + 0.05:
                break
            time.sleep(0.02)
        thread.join(timeout=10)
        values: list[float] = []
        previous = None
        for mtime in samples:
            if mtime is None or mtime >= 1e8:
                continue
            if previous is None or abs(mtime - previous) > 1e-9:
                values.append(mtime)
                previous = mtime
        busy_values = [value for value in values
                       if value > t0 + 0.05 and (timeout_event is None
                                                 or value <= timeout_event["t"])]
        stale_at_timeout = None
        if timeout_event is not None and values:
            last_before = max((value for value in values if value <= timeout_event["t"]),
                              default=None)
            if last_before is not None:
                stale_at_timeout = round((timeout_event["t"] - last_before) * 1000, 1)
        if timeout_event is not None:
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                if first_event(server.snapshot(), "Booting worker with pid:",
                               timeout_event["t"]):
                    break
                time.sleep(0.01)
        time.sleep(0.3)
        events = [event for event in server.snapshot() if event["t"] >= t0 - 0.05]
        timeout_event = first_event(events, "WORKER TIMEOUT", t0)
        sigabrt_event = first_event(events, "was sent SIGABRT", t0)
        sigkill_event = first_event(events, "was sent SIGKILL", t0)
        exit_event = first_event(events, "Worker exiting (pid:", t0)
        boot_event = None
        if timeout_event is not None:
            boot_event = first_event(events, "Booting worker with pid:", timeout_event["t"])
        return {
            "pid_before": pid_before,
            "status": response.get("status"),
            "error": response.get("error"),
            "elapsed_ms": response.get("elapsed_ms"),
            "timeout_ms": rel(timeout_event, t0),
            "sigabrt_line_ms": rel(sigabrt_event, t0),
            "sigkill_line_ms": rel(sigkill_event, t0),
            "worker_exiting_ms": rel(exit_event, t0),
            "respawn_ms": rel(boot_event, t0),
            "notify_total": len(values),
            "notify_count_while_busy": len(busy_values),
            "stale_at_timeout_ms": stale_at_timeout,
            "lines": value_lines(events, t0),
        }
    finally:
        server.stop()


def cell_pool_saturation() -> dict:
    server = Server(timeout=1, threads=2).start()
    try:
        server.wait_ready(timeout=20)
        time.sleep(0.2)
        pid_before = server.worker_pids()[-1]
        slow: list[dict] = [{}, {}]

        def slow_request(index: int) -> None:
            slow[index] = server.get("/sleep?ms=3000", timeout=20)

        t0 = time.monotonic()
        threads = [threading.Thread(target=slow_request, args=(index,)) for index in range(2)]
        for thread in threads:
            thread.start()
        time.sleep(0.2)
        queued = server.get("/ok", timeout=20)
        for thread in threads:
            thread.join(timeout=10)
        time.sleep(0.2)
        events = [event for event in server.snapshot() if event["t"] >= t0 - 0.05]
        return {
            "pid_before": pid_before,
            "pid_after": server.worker_pids()[-1],
            "queued_status": queued["status"],
            "queued_error": queued["error"],
            "queued_elapsed_ms": queued["elapsed_ms"],
            "slow_statuses": [item.get("status") for item in slow],
            "slow_errors": [item.get("error") for item in slow],
            "slow_elapsed_ms": [item.get("elapsed_ms") for item in slow],
            "timeout_lines": sum(1 for event in events if "WORKER TIMEOUT" in event["line"]),
            "respawn_lines": sum(1 for event in events
                                 if "Booting worker with pid:" in event["line"]),
            "lines": value_lines(events, t0),
        }
    finally:
        server.stop()


def summarize_runs(runs: list[dict], fields: list[str], extras: dict | None = None) -> dict:
    out: dict = {"runs": len(runs), "statuses": sorted({str(run.get("status")) for run in runs}),
                 "errors": sorted({str(run.get("error")) for run in runs})}
    for field in fields:
        values = [run.get(field) for run in runs if isinstance(run.get(field), (int, float))]
        out[field] = summarize(values)
    if extras:
        out.update(extras)
    return out


def main() -> None:
    calibration = []
    for _ in range(3):
        started = time.monotonic()
        wsgi_app.C_BLOCK.match(SUBJECT)
        calibration.append(round((time.monotonic() - started) * 1000, 1))
    c_call = summarize(calibration)
    print("c-block calibration (ms):", c_call)
    cells: dict = {}

    c_runs = [cell_c_block() for _ in range(RUNS)]
    for index, run in enumerate(c_runs, start=1):
        print(f"gthread_c_block_t1 run {index}/{RUNS}: status={run['status']} "
              f"error={run['error']} elapsed={run['elapsed_ms']} timeout={run['timeout_ms']} "
              f"sigabrt={run['sigabrt_line_ms']} sigkill={run['sigkill_line_ms']} "
              f"respawn={run['respawn_ms']}")
    c_summary = summarize_runs(c_runs, ["elapsed_ms", "timeout_ms", "sigkill_line_ms",
                                        "respawn_ms"], {
        "sigabrt_lines": sum(1 for run in c_runs if run["sigabrt_line_ms"] is not None),
        "sigkill_lines": sum(1 for run in c_runs if run["sigkill_line_ms"] is not None),
        "sigkill_gaps_ms": summarize([
            round(run["sigkill_line_ms"] - run["timeout_ms"], 1) for run in c_runs
            if run["sigkill_line_ms"] is not None and run["timeout_ms"] is not None]),
        "worker_exiting_lines": sum(1 for run in c_runs
                                    if run["worker_exiting_ms"] is not None),
        "kill_pct": round(sum(1 for run in c_runs if run["timeout_ms"] is not None)
                          / len(c_runs) * 100, 1),
        "notify_count_while_busy": summarize([run["notify_count_while_busy"] for run in c_runs]),
        "stale_at_timeout_ms": summarize([run["stale_at_timeout_ms"] for run in c_runs
                                          if run["stale_at_timeout_ms"] is not None]),
    })
    cells["gthread_c_block_t1"] = {
        "spec": {"timeout_s": 1, "worker": "gthread", "threads": 2, "path": "/c-block?n=27",
                 "subject": "27 a's and a b against (a+)+$", "c_call_ms": c_call},
        "runs": c_runs, "summary": c_summary}
    print("  ->", {key: c_summary[key] for key in ("statuses", "errors", "timeout_ms",
                                                   "sigkill_lines", "sigkill_gaps_ms")})

    p_runs = [cell_pool_saturation() for _ in range(RUNS)]
    for index, run in enumerate(p_runs, start=1):
        print(f"gthread_pool_saturation_t1 run {index}/{RUNS}: queued={run['queued_status']} "
              f"queued_elapsed={run['queued_elapsed_ms']} slow={run['slow_elapsed_ms']} "
              f"timeouts={run['timeout_lines']} respawns={run['respawn_lines']}")
    p_summary = {
        "runs": len(p_runs),
        "queued_statuses": sorted({str(run["queued_status"]) for run in p_runs}),
        "queued_elapsed_ms": summarize([run["queued_elapsed_ms"] for run in p_runs]),
        "slow_elapsed_ms": summarize([value for run in p_runs for value in run["slow_elapsed_ms"]
                                      if value is not None]),
        "slow_statuses": sorted({str(value) for run in p_runs for value in run["slow_statuses"]}),
        "timeout_lines_max": max(run["timeout_lines"] for run in p_runs),
        "respawn_lines_max": max(run["respawn_lines"] for run in p_runs),
        "worker_unchanged": sum(1 for run in p_runs if run["pid_before"] == run["pid_after"]),
    }
    cells["gthread_pool_saturation_t1"] = {
        "spec": {"timeout_s": 1, "worker": "gthread", "threads": 2,
                 "paths": ["/sleep?ms=3000", "/sleep?ms=3000", "/ok"],
                 "queued_after_s": 0.2},
        "runs": p_runs, "summary": p_summary}
    print("  ->", {key: p_summary[key] for key in ("queued_statuses", "queued_elapsed_ms",
                                                   "timeout_lines_max", "worker_unchanged")})

    record = {"probe": "gthread limits", "written":
              datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "runs_each": RUNS, "c_call_ms": c_call, "cells": cells}
    write_result(OUT, record)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
