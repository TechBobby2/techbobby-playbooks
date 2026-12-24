"""Does busy_timeout change a read-only refusal? Elapsed ms for a read-only write and a
write contended by a second writer process: 3 sessions x 15 rounds = 45 samples per cell.

    python3 probes/07_timeout.py        # writes results/07_timeout.json
"""
from __future__ import annotations

import math
import os
import pathlib
import shutil
import sqlite3
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SCRATCH = ROOT / "scratch" / "timeout"
RESULTS = ROOT / "results"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from common import save  # noqa: E402

SESSIONS = int(os.environ.get("PROBE07_SESSIONS", "3"))
ROUNDS = int(os.environ.get("PROBE07_ROUNDS", "15"))

# A second process that takes the write lock and keeps writing rows in that transaction
# until the timed connection has finished its attempt and the stop file appears.
WRITER = r"""
import os, sqlite3, sys, time
path, ready, stop = sys.argv[1], sys.argv[2], sys.argv[3]
con = sqlite3.connect(path, timeout=5.0, isolation_level=None)
con.execute("BEGIN IMMEDIATE")
con.execute("INSERT INTO t(v) VALUES('writer')")
open(ready, "w").close()
deadline = time.monotonic() + 30.0
while not os.path.exists(stop) and time.monotonic() < deadline:
    con.execute("INSERT INTO t(v) VALUES('writer')")
    time.sleep(0.002)
con.execute("COMMIT")
con.close()
"""


def fresh(folder: pathlib.Path, mode: int = 0o644) -> pathlib.Path:
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    path = folder / "app.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"r{i}",) for i in range(3)])
    con.commit()
    con.close()
    os.chmod(path, mode)
    return path


def timed_write(path: pathlib.Path, timeout: float) -> dict:
    con = sqlite3.connect(str(path), timeout=timeout)
    started = time.perf_counter()
    try:
        con.execute("INSERT INTO t(v) VALUES('x')")
        con.commit()
        code, name, message, ok = None, None, None, True
    except sqlite3.OperationalError as exc:
        code = getattr(exc, "sqlite_errorcode", None)
        name = getattr(exc, "sqlite_errorname", None)
        message = str(exc)
        ok = False
    elapsed = (time.perf_counter() - started) * 1000
    con.close()
    return {"elapsed_ms": elapsed, "sqlite_errorcode": code, "sqlite_errorname": name,
            "error_message": message, "timeout_s": timeout, "write_ok": ok}


def readonly_cell(timeout: float):
    def produce():
        folder = SCRATCH / "readonly"
        path = fresh(folder, 0o444)
        try:
            return timed_write(path, timeout)
        finally:
            os.chmod(path, 0o644)
            shutil.rmtree(folder, ignore_errors=True)
    return produce


def contended_cell(timeout: float):
    def produce():
        folder = SCRATCH / "contended"
        path = fresh(folder)
        ready = folder / "writer.ready"
        stop = folder / "writer.stop"
        writer = subprocess.Popen([sys.executable, "-c", WRITER, str(path), str(ready),
                                   str(stop)], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 10.0
            while not ready.exists():
                if writer.poll() is not None:
                    raise RuntimeError(f"the competing writer exited: {writer.stderr.read()}")
                if time.monotonic() > deadline:
                    raise RuntimeError("the competing writer never took the lock")
                time.sleep(0.0005)
            return timed_write(path, timeout)
        finally:
            stop.write_text("stop")
            try:
                writer.wait(timeout=15)
            except subprocess.TimeoutExpired:
                writer.kill()
                writer.wait()
            shutil.rmtree(folder, ignore_errors=True)
    return produce


def free_cell():
    def produce():
        folder = SCRATCH / "free"
        path = fresh(folder)
        try:
            return timed_write(path, 0.0)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    return produce


def p95(samples: list[float]) -> float:
    """Nearest-rank 95th percentile: the smallest sample at least 95% of n values are below."""
    ordered = sorted(samples)
    rank = math.ceil(0.95 * len(ordered))
    return ordered[rank - 1]


def main() -> None:
    SCRATCH.mkdir(parents=True, exist_ok=True)
    cells = {}
    for key, produce in (("readonly_timeout5", readonly_cell(5.0)),
                         ("readonly_timeout0", readonly_cell(0.0)),
                         ("locked_timeout5", contended_cell(5.0)),
                         ("locked_timeout0", contended_cell(0.0)),
                         ("free_timeout0", free_cell())):
        samples: list[dict] = []
        session_medians: list[float] = []
        for _session in range(SESSIONS):
            rounds = [produce() for _ in range(ROUNDS)]
            samples.extend(rounds)
            session_medians.append(statistics.median(run["elapsed_ms"] for run in rounds))
        times = [run["elapsed_ms"] for run in samples]
        first = samples[0]
        names = {run["sqlite_errorname"] for run in samples}
        codes = {run["sqlite_errorcode"] for run in samples}
        if len(names) != 1 or len(codes) != 1:
            raise SystemExit(f"{key}: the outcome changed between samples: {names} {codes}")
        cells[key] = {
            "samples_ms": times,
            "median_ms": statistics.median(times),
            "p95_ms": p95(times),
            "min_ms": min(times),
            "max_ms": max(times),
            "session_medians_ms": session_medians,
            "session_low_ms": min(session_medians),
            "session_high_ms": max(session_medians),
            "sqlite_errorcode": first["sqlite_errorcode"],
            "sqlite_errorname": first["sqlite_errorname"],
            "error_message": first["error_message"],
            "timeout_s": first["timeout_s"],
            "sessions": SESSIONS,
            "rounds_each": ROUNDS,
            "samples": len(samples),
            "write_ok_runs": sum(1 for run in samples if run["write_ok"]),
            "runs_ms": times,
        }
        print(f"{key:20} median={cells[key]['median_ms']:9.3f} p95={cells[key]['p95_ms']:9.3f} "
              f"range={cells[key]['min_ms']:.3f}-{cells[key]['max_ms']:.3f} "
              f"sessions={cells[key]['session_low_ms']:.3f}-{cells[key]['session_high_ms']:.3f} "
              f"{cells[key]['sqlite_errorname']} ok={cells[key]['write_ok_runs']}/{len(samples)}",
              flush=True)
    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "samples_each": SESSIONS * ROUNDS,
                        "samples_total": len(cells) * SESSIONS * ROUNDS},
               "cells": cells}
    save("07_timeout.json", payload)


if __name__ == "__main__":
    main()
