#!/usr/bin/env python3
"""Experiment D driver: what each connection layout costs per call.

    python3 cost_driver.py <layout>
"""
from __future__ import annotations

import json
import queue
import sqlite3
import sys
import threading
import time

from lab import fresh_db

LAYOUTS = ["single_shared", "shared_locked_4", "thread_local_4", "connect_per_call_1",
           "connect_per_call_4", "pool_queue_4"]
CALLS = 1000


def open_conn(path: str, shared: bool = False):
    conn = sqlite3.connect(path, check_same_thread=not shared)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def call(conn) -> int:
    conn.execute("INSERT INTO items(name) VALUES ('c')")
    conn.commit()
    row = conn.execute("SELECT count(*) FROM items").fetchone()[0]
    return row


def main() -> None:
    layout = sys.argv[1]
    if layout not in LAYOUTS:
        raise SystemExit(f"unknown layout {layout!r}")
    path = fresh_db()
    setup = sqlite3.connect(path)
    setup.execute("PRAGMA journal_mode=WAL")
    setup.execute("PRAGMA synchronous=NORMAL")
    setup.close()

    state = {"connections": 0}
    state_lock = threading.Lock()

    threads_count = 4 if layout.endswith("_4") else 1
    per_thread = CALLS // threads_count

    def bump() -> None:
        with state_lock:
            state["connections"] += 1

    def worker(worker_id: int) -> None:
        if layout == "single_shared":
            conn = open_conn(path)
            bump()
            for _ in range(per_thread):
                call(conn)
            conn.close()
            return
        if layout == "shared_locked_4":
            conn = shared_conn
            for _ in range(per_thread):
                with shared_lock:
                    call(conn)
            return
        if layout == "thread_local_4":
            conn = open_conn(path)
            bump()
            for _ in range(per_thread):
                call(conn)
            conn.close()
            return
        if layout in ("connect_per_call_1", "connect_per_call_4"):
            for _ in range(per_thread):
                conn = sqlite3.connect(path)
                conn.execute("PRAGMA busy_timeout=5000")
                bump()
                call(conn)
                conn.close()
            return
        if layout == "pool_queue_4":
            for _ in range(per_thread):
                conn = pool.get()
                call(conn)
                pool.put(conn)
            return
        raise SystemExit("unreachable")

    shared_conn = None
    shared_lock = threading.Lock()
    pool: queue.Queue = queue.Queue()
    if layout == "shared_locked_4":
        shared_conn = open_conn(path, shared=True)
        bump()
    if layout == "pool_queue_4":
        for _ in range(4):
            pool.put(open_conn(path, shared=True))
            bump()

    started = time.perf_counter()
    threads = [threading.Thread(target=worker, args=(index,))
               for index in range(threads_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if shared_conn is not None:
        shared_conn.close()
    if layout == "pool_queue_4":
        while not pool.empty():
            pool.get().close()
    check = sqlite3.connect(path)
    rows = check.execute("SELECT count(*) FROM items").fetchone()[0]
    check.close()
    record = {
        "layout": layout,
        "calls": CALLS,
        "threads": threads_count,
        "connections": state["connections"],
        "elapsed_ms": round(elapsed_ms, 3),
        "ms_per_call": round(elapsed_ms / CALLS, 4),
        "rows": rows,
    }
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
