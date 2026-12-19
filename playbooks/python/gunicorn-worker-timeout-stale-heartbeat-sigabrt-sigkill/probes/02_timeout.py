"""The sync worker's timeout matrix: a request shorter than --timeout, at the edge, longer,
across three timeout values, and with the timer disabled.

    python3 probes/02_timeout.py     # 7 cells x 5 runs -> results/02_timeout.json
"""
from __future__ import annotations

import datetime
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from gprobe import Server, summarize, write_result  # noqa: E402

RUNS = 5
OUT = "02_timeout.json"
# The arbiter checks the heartbeat on a 1.0 s tick. Spreading the request start across
# that tick gives the five runs five different phases instead of one.
STAGGER = [0.0, 0.2, 0.4, 0.6, 0.8]

CELLS = [
    # name, timeout (s), sleep (ms), expectation
    ("ok_t1_200", 1, 200, "ok"),
    ("under_t1_900", 1, 900, "ok"),
    ("over_t1_1100", 1, 1100, "timeout"),
    ("over_t1_3000", 1, 3000, "timeout"),
    ("over_t2_5000", 2, 5000, "timeout"),
    ("over_t3_6000", 3, 6000, "timeout"),
    ("zero_t0_2500", 0, 2500, "ok"),
]


def first_after(events: list[dict], needle: str, after: float) -> dict | None:
    for event in events:
        if event["t"] >= after and needle in event["line"]:
            return event
    return None


def run_once(timeout_s: int, sleep_ms: int, stagger_s: float = 0.0) -> dict:
    server = Server(timeout=timeout_s).start()
    try:
        server.wait_ready(timeout=15)
        if stagger_s:
            time.sleep(stagger_s)
        pid_before = server.worker_pids()[-1]
        t0 = time.monotonic()
        response = server.get(f"/sleep?ms={sleep_ms}", timeout=20)
        timeout_event = first_after(server.snapshot(), "WORKER TIMEOUT", t0)
        respawn_event = None
        if timeout_event is not None:
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                respawn_event = first_after(server.snapshot(), "Booting worker with pid:",
                                            timeout_event["t"])
                if respawn_event is not None:
                    break
                time.sleep(0.01)
        else:
            time.sleep(0.3)
        events = [event for event in server.snapshot() if event["t"] >= t0 - 0.1]
        timeout_event = first_after(events, "WORKER TIMEOUT", t0)
        error_event = first_after(events, "Error handling request", t0)
        exit_event = first_after(events, "Worker exiting (pid:", t0)
        reap_event = None
        for event in events:
            if event["t"] >= t0 and ("was sent SIG" in event["line"]
                                     or "exited with code" in event["line"]):
                reap_event = event
                break
        boot_event = first_after(events, "Booting worker with pid:",
                                 timeout_event["t"] if timeout_event else 1e18)

        def rel(event: dict | None) -> float | None:
            return None if event is None else round((event["t"] - t0) * 1000, 1)

        return {
            "pid_before": pid_before,
            "status": response["status"],
            "error": response["error"],
            "elapsed_ms": response["elapsed_ms"],
            "timeout_ms": rel(timeout_event),
            "error_line_ms": rel(error_event),
            "worker_exiting_ms": rel(exit_event),
            "reap_ms": rel(reap_event),
            "reap_line": reap_event["line"].split("] ")[-1] if reap_event else None,
            "respawn_ms": rel(boot_event),
            "respawn_pid": int(boot_event["line"].rsplit("pid: ", 1)[1])
            if boot_event else None,
            "lines": [{"ms": round((event["t"] - t0) * 1000, 1), "line": event["line"]}
                      for event in events if not event["line"].startswith("  ")
                      and not event["line"].startswith("Traceback")
                      and not event["line"].startswith("SystemExit")],
        }
    finally:
        server.stop()


def summarize_cell(runs: list[dict], timeout_s: int) -> dict:
    timeouts = [run["timeout_ms"] for run in runs if run["timeout_ms"] is not None]
    overhead = [round(value - timeout_s * 1000, 1) for value in timeouts]
    respawn_gaps = [round(run["respawn_ms"] - run["timeout_ms"], 1)
                    for run in runs if run["timeout_ms"] is not None
                    and run["respawn_ms"] is not None]
    exit_gaps = [round(run["worker_exiting_ms"] - run["timeout_ms"], 1)
                 for run in runs if run["timeout_ms"] is not None
                 and run["worker_exiting_ms"] is not None]
    return {
        "runs": len(runs),
        "statuses": sorted({str(run["status"]) for run in runs}),
        "errors": sorted({str(run["error"]) for run in runs}),
        "timeout_runs": len(timeouts),
        "timeout_ms": summarize(timeouts),
        "overhead_ms": summarize(overhead),
        "respawn_gap_ms": summarize(respawn_gaps),
        "exit_gap_ms": summarize(exit_gaps),
        "elapsed_ms": summarize([run["elapsed_ms"] for run in runs]),
        "error_line_ms": summarize([run["error_line_ms"] for run in runs]),
        "reap_lines": sorted({run["reap_line"] for run in runs if run["reap_line"]}),
    }


def main() -> None:
    cells = {}
    for name, timeout_s, sleep_ms, expectation in CELLS:
        runs = []
        for index in range(RUNS):
            run = run_once(timeout_s, sleep_ms, STAGGER[index])
            run["stagger_s"] = STAGGER[index]
            runs.append(run)
            print(f"{name} run {index + 1}/{RUNS}: status={run['status']} "
                  f"error={run['error']} elapsed={run['elapsed_ms']}ms "
                  f"timeout={run['timeout_ms']} respawn={run['respawn_ms']}")
        cells[name] = {
            "spec": {"timeout_s": timeout_s, "sleep_ms": sleep_ms,
                     "expectation": expectation},
            "runs": runs,
            "summary": summarize_cell(runs, timeout_s),
        }
        print("  ->", cells[name]["summary"]["timeout_ms"],
              cells[name]["summary"]["overhead_ms"])
    record = {
        "probe": "timeout matrix (sync worker)",
        "written": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "runs_each": RUNS,
        "cells": cells,
    }
    write_result(OUT, record)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
