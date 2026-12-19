"""The neighbours of the timeout: the client's view, the gthread and UvicornWorker workers,
a slow boot before the first heartbeat, a crash at boot, and a shutdown that ends in SIGKILL.

    python3 probes/05_extra.py     # 9 cells x 5 runs -> results/05_extra.json
"""
from __future__ import annotations

import datetime
import pathlib
import signal
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from gprobe import Server, summarize, write_result  # noqa: E402

RUNS = 5
OUT = "05_extra.json"
UVICORN = "uvicorn.workers.UvicornWorker"


def first_event(events: list[dict], needle: str, after: float = 0.0) -> dict | None:
    for event in events:
        if event["t"] >= after and needle in event["line"]:
            return event
    return None


def rel(event: dict | None, t0: float) -> float | None:
    return None if event is None else round((event["t"] - t0) * 1000, 1)


def value_lines(events: list[dict], t0: float) -> list[dict]:
    keep = ("WORKER TIMEOUT", "was sent SIG", "exited with code", "Worker exiting",
            "Booting worker", "Listening at", "Using worker", "Shutting down", "Reason:",
            "Handling signal", "Error handling request", "Internal Server Error",
            "Application startup complete")
    return [{"ms": round((event["t"] - t0) * 1000, 1), "line": event["line"]}
            for event in events if any(key in event["line"] for key in keep)]


# ------------------------------------------------------------------ client view (raw socket)
def cell_client(path: str) -> dict:
    server = Server(timeout=1).start()
    try:
        server.wait_ready(timeout=15)
        time.sleep(0.2)
        t0 = time.monotonic()
        raw = server.raw_get(path)
        status_line = raw["head"].split("\r\n", 1)[0]
        body = raw["bytes"]
        timeout_event = server.wait("WORKER TIMEOUT", timeout=4.0, after=t0)
        time.sleep(0.25)
        events = [event for event in server.snapshot() if event["t"] >= t0 - 0.05]
        return {
            "status_line": status_line,
            "bytes": raw["bytes"],
            "ending": raw["ending"],
            "elapsed_ms": raw["elapsed_ms"],
            "timeout_ms": rel(timeout_event, t0),
            "has_error_page": "Internal Server Error" in raw["head"] or body > 200,
            "lines": value_lines(events, t0),
        }
    finally:
        server.stop()


# ------------------------------------------------------------------ worker classes
def cell_request(server_args: dict, path: str, max_wait: float = 8.0) -> dict:
    server = Server(**server_args).start()
    try:
        server.wait_ready(timeout=20)
        time.sleep(0.25)
        pid_before = server.worker_pids()[-1]
        t0 = time.monotonic()
        response = server.get(path, timeout=15)
        timeout_event = first_event(server.snapshot(), "WORKER TIMEOUT", t0)
        if timeout_event is not None:
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline:
                if first_event(server.snapshot(), "Booting worker with pid:", timeout_event["t"]):
                    break
                time.sleep(0.01)
        time.sleep(0.3)
        events = [event for event in server.snapshot() if event["t"] >= t0 - 0.05]
        timeout_event = first_event(events, "WORKER TIMEOUT", t0)
        sigabrt = first_event(events, "was sent SIGABRT", t0)
        sigkill = first_event(events, "was sent SIGKILL", t0)
        exit_line = first_event(events, "Worker exiting (pid:", t0)
        boot = None
        if timeout_event is not None:
            boot = first_event(events, "Booting worker with pid:", timeout_event["t"])
        return {
            "status": response["status"],
            "error": response["error"],
            "elapsed_ms": response["elapsed_ms"],
            "pid_before": pid_before,
            "timeout_ms": rel(timeout_event, t0),
            "sigabrt_line_ms": rel(sigabrt, t0),
            "sigkill_line_ms": rel(sigkill, t0),
            "worker_exiting_ms": rel(exit_line, t0),
            "respawn_ms": rel(boot, t0),
            "lines": value_lines(events, t0),
        }
    finally:
        server.stop()


# ------------------------------------------------------------------ slow boot and preload
def cell_boot(preload: bool, boot_ms: int = 2500) -> dict:
    server = Server(app="slow_app:app", timeout=1, preload=preload,
                    env={"GPROBE_BOOT_MS": str(boot_ms)}).start()
    try:
        started = server.started_at
        first_notify = None
        pre_notify_age = None
        samples: list[tuple[float, float | None, float | None]] = []   # (now, mtime, age)
        ready = None
        response: dict = {}

        def do_get() -> None:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    server.wait_port(timeout=20)
                except Exception:  # noqa: BLE001 - the port line may still be coming
                    time.sleep(0.02)
                    continue
                result = server.get("/ok", timeout=15)
                if result["status"] == 200:
                    response.update(result)
                    return
                time.sleep(0.05)

        thread = threading.Thread(target=do_get)
        thread.start()
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline and not response:
            now = time.monotonic()
            pids = server.worker_pids()
            mtime = server.heartbeat_mtime(pids[-1]) if pids else None
            age = None if mtime is None else round(mtime - now, 3)
            samples.append((now, mtime, age))
            if mtime is not None and mtime < 1e8 and first_notify is None:
                first_notify = now
            if mtime is not None and mtime >= 1e8 and pre_notify_age is None:
                pre_notify_age = round(mtime - now, 1)
            time.sleep(0.02)
        thread.join(timeout=5)
        if response:
            ready = response["done_at"]
        time.sleep(0.2)
        events = server.snapshot()
        boot = first_event(events, "Booting worker with pid:")
        listening = first_event(events, "Listening at:")
        starting = first_event(events, "Starting gunicorn")
        timeouts = [event for event in events if "WORKER TIMEOUT" in event["line"]]
        return {
            "status": response.get("status"),
            "error": response.get("error"),
            "start_line_ms": rel(starting, started),
            "listen_ms": rel(listening, started),
            "boot_line_ms": rel(boot, started),
            "first_notify_ms": None if first_notify is None else round((first_notify - started) * 1000, 1),
            "pre_notify_age_s": pre_notify_age,
            "ready_ms": None if ready is None else round((ready - started) * 1000, 1),
            "request_elapsed_ms": response.get("elapsed_ms"),
            "timeout_lines": len(timeouts),
            "lines": value_lines(events, started),
        }
    finally:
        server.stop()


# ------------------------------------------------------------------ crash at boot
def cell_boot_crash() -> dict:
    server = Server(app="broken_app:app", timeout=1).start()
    try:
        started = server.started_at
        try:
            exit_code = server.proc.wait(timeout=8)
        except Exception:  # noqa: BLE001 - a master that does not exit is a result too
            exit_code = None
        exited_at = time.monotonic()
        server.stop()
        events = server.snapshot()
        return {
            "master_exit_code": exit_code,
            "exit_after_ms": round((exited_at - started) * 1000, 1) if exit_code is not None else None,
            "lines": value_lines(events, started),
        }
    finally:
        server.stop()


# ------------------------------------------------------------------ graceful shutdown with an
# in-flight request that outlives --graceful-timeout
def cell_graceful() -> dict:
    server = Server(timeout=1, graceful_timeout=1).start()
    try:
        server.wait_ready(timeout=15)
        pid_worker = server.worker_pids()[-1]
        result: dict = {}

        def do_request() -> None:
            result["response"] = server.get("/sleep?ms=3000", timeout=15)

        thread = threading.Thread(target=do_request)
        thread.start()
        t_send = time.monotonic()
        time.sleep(0.3)
        t_term = time.monotonic()
        try:
            os_kill(server.proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            exit_code = server.proc.wait(timeout=6)
        except Exception:  # noqa: BLE001
            exit_code = None
        master_exit_at = time.monotonic()
        thread.join(timeout=8)
        time.sleep(0.2)
        events = server.snapshot()
        response = result.get("response") or {}
        shutdown_event = first_event(events, "Shutting down: Master", t_term)
        sigkill_event = first_event(events, "was sent SIGKILL", t_term)
        sigterm_event = first_event(events, "was sent SIGTERM", t_term)
        worker_exiting = first_event(events, "Worker exiting", t_term)
        worker_state = proc_state(pid_worker)
        return {
            "status": response.get("status"),
            "error": response.get("error"),
            "client_after_sigterm_ms": None if not response
            else round((response["done_at"] - t_term) * 1000, 1),
            "elapsed_ms": response.get("elapsed_ms"),
            "graceful_ms": round((master_exit_at - t_term) * 1000, 1),
            "master_exit_code": exit_code,
            "sigterm_line_ms": rel(sigterm_event, t_term),
            "shutdown_line_ms": rel(shutdown_event, t_term),
            "sigkill_line_ms": rel(sigkill_event, t_term),
            "worker_exiting_ms": rel(worker_exiting, t_term),
            "worker_state_after": worker_state,
            "lines": value_lines(events, t_send),
        }
    finally:
        server.stop()


def os_kill(pid: int, sig: int) -> None:
    import os
    os.kill(pid, sig)


def proc_state(pid: int) -> str | None:
    """The single-letter state from /proc/<pid>/stat: Z zombie, S sleeping, R running..."""
    try:
        data = pathlib.Path(f"/proc/{pid}/stat").read_text()
        return data.rsplit(") ", 1)[1].split()[0]
    except (OSError, IndexError):
        return None


def summarize_cell(runs: list[dict], fields: list[str]) -> dict:
    out = {"runs": len(runs),
           "statuses": sorted({str(run.get("status")) for run in runs}),
           "errors": sorted({str(run.get("error")) for run in runs})}
    for field in fields:
        values = [run.get(field) for run in runs if isinstance(run.get(field), (int, float))]
        out[field] = summarize(values)
    return out


def main() -> None:
    cells: dict = {}

    def run_cell(name: str, fn, fields: list[str], spec: dict) -> None:
        runs = [fn() for _ in range(RUNS)]
        for index, run in enumerate(runs, start=1):
            short = {key: run.get(key) for key in fields if key in run}
            print(f"{name} run {index}/{RUNS}: {short}")
        cells[name] = {"spec": spec, "runs": runs, "summary": summarize_cell(runs, fields)}

    run_cell("client_timeout_500", lambda: cell_client("/sleep?ms=3000"),
             ["bytes", "elapsed_ms", "timeout_ms"], {"timeout_s": 1, "path": "/sleep?ms=3000"})
    run_cell("client_partial_200", lambda: cell_client("/partial"),
             ["bytes", "elapsed_ms", "timeout_ms"], {"timeout_s": 1, "path": "/partial"})
    run_cell("gthread_sleep", lambda: cell_request(dict(timeout=1, threads=2), "/sleep?ms=3000"),
             ["elapsed_ms", "timeout_ms", "respawn_ms"], {"timeout_s": 1, "worker": "gthread",
                                                          "threads": 2, "path": "/sleep?ms=3000"})
    run_cell("uvicorn_async_t2",
             lambda: cell_request(dict(timeout=2, app="asgi_app:app", worker_class=UVICORN),
                                  "/async-sleep?ms=3000"),
             ["elapsed_ms", "timeout_ms", "respawn_ms"],
             {"timeout_s": 2, "worker": "uvicorn", "path": "/async-sleep?ms=3000"})
    run_cell("uvicorn_block_t2",
             lambda: cell_request(dict(timeout=2, app="asgi_app:app", worker_class=UVICORN),
                                  "/block-sleep?ms=3500"),
             ["elapsed_ms", "timeout_ms", "sigabrt_line_ms", "respawn_ms"],
             {"timeout_s": 2, "worker": "uvicorn", "path": "/block-sleep?ms=3500"})
    run_cell("boot_slow_t1", lambda: cell_boot(preload=False),
             ["start_line_ms", "boot_line_ms", "first_notify_ms", "pre_notify_age_s",
              "ready_ms", "timeout_lines"], {"timeout_s": 1, "boot_ms": 2500, "preload": False})
    run_cell("boot_preload_t1", lambda: cell_boot(preload=True),
             ["start_line_ms", "boot_line_ms", "first_notify_ms", "ready_ms", "timeout_lines"],
             {"timeout_s": 1, "boot_ms": 2500, "preload": True})
    run_cell("boot_crash", cell_boot_crash, ["master_exit_code", "exit_after_ms"],
             {"timeout_s": 1, "app": "broken_app:app"})
    run_cell("graceful_shutdown", cell_graceful,
             ["client_after_sigterm_ms", "graceful_ms", "master_exit_code",
              "shutdown_line_ms", "sigkill_line_ms"], {"timeout_s": 1, "graceful_timeout": 1,
                                                       "in_flight_ms": 3000})
    record = {"probe": "extra", "written":
              datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "runs_each": RUNS, "cells": cells}
    write_result(OUT, record)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
