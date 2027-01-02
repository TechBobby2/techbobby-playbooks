#!/usr/bin/env python3
"""Write-contention driver for the per-request layout: 4 threads, one connection per call.

    python3 busy_driver.py <case>

Each of four threads makes 250 calls; a call is sqlite3.connect(path, timeout=...) -> INSERT
-> commit -> SELECT count(*) -> close, the work of the per_request endpoint in Experiment C,
without a server. The database is a fresh file in the default (rollback journal) mode, the
same fresh_db() Experiment C hands its layouts.
"""
from __future__ import annotations

import collections
import json
import sqlite3
import sys
import threading
import time

from lab import fresh_db

CASES = {
    "per_request_default": 5.0,      # sqlite3.connect's own default timeout (5 s busy wait)
    "per_request_50ms": 0.05,
    "per_request_timeout0": 0.0,
}
THREADS = 4
CALLS = 1000


def main() -> None:
    case = sys.argv[1]
    if case not in CASES:
        raise SystemExit(f"unknown case {case!r}")
    timeout = CASES[case]
    path = fresh_db()
    counters: dict = {"ok": 0, "locked": 0, "other": collections.Counter(),
                      "locked_by_stage": collections.Counter()}
    lock = threading.Lock()
    per_thread = CALLS // THREADS

    def call() -> None:
        stage = "connect"
        conn = None
        try:
            conn = sqlite3.connect(path, timeout=timeout)
            stage = "insert"
            conn.execute("INSERT INTO items(name) VALUES ('r')")
            stage = "commit"
            conn.commit()
            stage = "select"
            conn.execute("SELECT count(*) FROM items").fetchone()
            with lock:
                counters["ok"] += 1
        except Exception as exc:                                           # noqa: BLE001
            with lock:
                if "database is locked" in str(exc):
                    counters["locked"] += 1
                    counters["locked_by_stage"][stage] += 1
                else:
                    counters["other"][f"{type(exc).__name__}: {exc}"] += 1
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:                                          # noqa: BLE001
                    pass

    def worker() -> None:
        for _ in range(per_thread):
            call()

    started = time.perf_counter()
    threads = [threading.Thread(target=worker) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    check = sqlite3.connect(path)
    journal = check.execute("PRAGMA journal_mode").fetchone()[0]
    rows = check.execute("SELECT count(*) FROM items").fetchone()[0]
    check.close()
    record = {
        "case": case, "timeout_s": timeout, "threads": THREADS, "calls": CALLS,
        "journal_mode": journal, "ok": counters["ok"], "locked": counters["locked"],
        "locked_by_stage": {stage: counters["locked_by_stage"].get(stage, 0)
                            for stage in ("connect", "insert", "commit", "select")},
        "other": dict(counters["other"]), "rows": rows, "elapsed_ms": round(elapsed_ms, 1),
    }
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
