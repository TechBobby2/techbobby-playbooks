"""What the arbiter sends when the heartbeat is stale, and what the worker does with it.

Three handlers for the same timeout: the stock one, one that ignores SIGABRT (so the next
arbiter tick sends SIGKILL), and one that records the signal and exits with code 42.

    python3 probes/04_signals.py     # 3 cells x 5 runs -> results/04_signals.json
"""
from __future__ import annotations

import datetime
import json
import pathlib
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from gprobe import Server, summarize, write_result  # noqa: E402

RUNS = 5
OUT = "04_signals.json"

CELLS = [
    ("sig_default", "/sleep?ms=3000"),
    ("sig_ignore", "/ignore-abort"),
    ("sig_catch", "/catch-abort"),
]


def line_event(events: list[dict], needle: str, after: float) -> dict | None:
    for event in events:
        if event["t"] >= after and needle in event["line"]:
            return event
    return None


def run_once(name: str, path: str) -> dict:
    handle = tempfile.NamedTemporaryFile(prefix="gprobe-abort-", suffix=".jsonl", delete=False)
    abort_log = pathlib.Path(handle.name)
    handle.close()
    server = Server(timeout=1, env={"GPROBE_ABORT_LOG": str(abort_log)}).start()
    try:
        server.wait_ready(timeout=15)
        pid = server.worker_pids()[-1]
        time.sleep(0.2)
        rss_before = server.worker_rss_kb(pid)
        t0 = time.monotonic()
        response = server.get(path, timeout=20)
        timeout_event = server.wait("WORKER TIMEOUT", timeout=4.0, after=t0)
        # Let the aftermath (reap line, respawn) land in the log.
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            events = server.snapshot()
            if line_event(events, "Booting worker with pid:", timeout_event["t"] if timeout_event else t0):
                break
            time.sleep(0.02)
        time.sleep(0.3)
        events = [event for event in server.snapshot() if event["t"] >= t0 - 0.05]

        def rel(event: dict | None) -> float | None:
            return None if event is None else round((event["t"] - t0) * 1000, 1)

        timeout_event = line_event(events, "WORKER TIMEOUT", t0)
        sigkill_event = line_event(events, "was sent SIGKILL", t0)
        sigabrt_event = line_event(events, "was sent SIGABRT", t0)
        code_event = line_event(events, "exited with code", t0)
        exiting_event = line_event(events, "Worker exiting (pid:", t0)
        error_event = line_event(events, "Error handling request", t0)
        boot_event = None
        if timeout_event is not None:
            boot_event = next((event for event in events if event["t"] > timeout_event["t"]
                               and "Booting worker with pid:" in event["line"]), None)
        abort_record = None
        if abort_log.exists() and abort_log.read_text().strip():
            abort_record = json.loads(abort_log.read_text().splitlines()[0])
        return {
            "pid": pid,
            "rss_kb": rss_before,
            "status": response["status"],
            "error": response["error"],
            "elapsed_ms": response["elapsed_ms"],
            "timeout_ms": rel(timeout_event),
            "sigabrt_line_ms": rel(sigabrt_event),
            "sigkill_line_ms": rel(sigkill_event),
            "code_line_ms": rel(code_event),
            "code_line": code_event["line"].split("] ")[-1] if code_event else None,
            "sigkill_line": sigkill_event["line"].split("] ")[-1] if sigkill_event else None,
            "worker_exiting_ms": rel(exiting_event),
            "error_line_ms": rel(error_event),
            "respawn_ms": rel(boot_event),
            "reap_gap_ms": None if timeout_event is None or not (sigkill_event or code_event)
            else round(((sigkill_event or code_event)["t"] - timeout_event["t"]) * 1000, 1),
            "abort_signum": None if abort_record is None else abort_record["signum"],
            "abort_handler_ms": None if abort_record is None
            else round((abort_record["t"] - t0) * 1000, 1),
            "abort_pid_matches": None if abort_record is None else abort_record["pid"] == pid,
            "lines": [{"ms": round((event["t"] - t0) * 1000, 1), "line": event["line"]}
                      for event in events if not event["line"].startswith((" ", "Traceback",
                                                                            "SystemExit", "  "))],
        }
    finally:
        server.stop()
        try:
            abort_log.unlink()
        except OSError:
            pass


def summarize_cell(runs: list[dict]) -> dict:
    def col(key: str) -> list:
        return [run[key] for run in runs if run.get(key) is not None]

    return {
        "runs": len(runs),
        "statuses": sorted({str(run["status"]) for run in runs}),
        "errors": sorted({str(run["error"]) for run in runs}),
        "rss_kb": summarize(col("rss_kb")),
        "timeout_ms": summarize(col("timeout_ms")),
        "sigabrt_line_ms": summarize(col("sigabrt_line_ms")),
        "sigkill_line_ms": summarize(col("sigkill_line_ms")),
        "code_line_ms": summarize(col("code_line_ms")),
        "worker_exiting_ms": summarize(col("worker_exiting_ms")),
        "respawn_ms": summarize(col("respawn_ms")),
        "reap_gap_ms": summarize(col("reap_gap_ms")),
        "abort_handler_ms": summarize(col("abort_handler_ms")),
        "abort_signum": sorted({run["abort_signum"] for run in runs
                                if run.get("abort_signum") is not None}),
        "code_lines": sorted({run["code_line"] for run in runs if run.get("code_line")}),
        "sigkill_lines": sorted({run["sigkill_line"] for run in runs
                                 if run.get("sigkill_line")}),
        "timeout_runs": len(col("timeout_ms")),
    }


def main() -> None:
    cells = {}
    for name, path in CELLS:
        runs = []
        for index in range(RUNS):
            run = run_once(name, path)
            runs.append(run)
            print(f"{name} run {index + 1}/{RUNS}: status={run['status']} error={run['error']} "
                  f"elapsed={run['elapsed_ms']} timeout={run['timeout_ms']} "
                  f"sigkill={run['sigkill_line_ms']} code={run['code_line_ms']} "
                  f"respawn={run['respawn_ms']} signum={run['abort_signum']} "
                  f"handler={run['abort_handler_ms']} rss={run['rss_kb']}")
        cells[name] = {"spec": {"path": path, "timeout_s": 1},
                       "runs": runs, "summary": summarize_cell(runs)}
    record = {"probe": "signals", "written":
              datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "runs_each": RUNS, "cells": cells}
    write_result(OUT, record)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
