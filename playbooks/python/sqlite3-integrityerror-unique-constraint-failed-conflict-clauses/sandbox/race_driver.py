#!/usr/bin/env python3
"""Four threads, one connection each, the same 200 keys: measure what each write shape does."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time

THREADS = 4
ITERS = 200


def worker(method: str, path: str, barrier: threading.Barrier, result: dict, tid: int) -> None:
    con = sqlite3.connect(path, timeout=10.0)
    barrier.wait()
    for i in range(ITERS):
        key = f"k{i}"
        try:
            if method == "check_then_insert":
                row = con.execute("SELECT 1 FROM t WHERE k = ?", (key,)).fetchone()
                if row is None:
                    con.execute("INSERT INTO t(k, v) VALUES (?, ?)", (key, tid * 100000 + i))
                    con.commit()
            elif method == "insert_then_update":
                try:
                    con.execute("INSERT INTO t(k, v) VALUES (?, ?)", (key, tid * 100000 + i))
                    con.commit()
                except sqlite3.IntegrityError:
                    result["integrity"] += 1
                    con.execute("UPDATE t SET v = ? WHERE k = ?", (tid * 100000 + i, key))
                    con.commit()
            elif method == "insert_or_ignore":
                cur = con.execute("INSERT OR IGNORE INTO t(k, v) VALUES (?, ?)",
                                  (key, tid * 100000 + i))
                con.commit()
                if cur.rowcount == 0:
                    result["ignored"] += 1
            elif method == "upsert":
                con.execute("INSERT INTO t(k, v) VALUES (?, ?) "
                            "ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                            (key, tid * 100000 + i))
                con.commit()
        except sqlite3.IntegrityError:
            result["integrity"] += 1
            result["uncaught"] += 1
        except sqlite3.OperationalError:
            result["locked"] += 1
    con.close()


def main() -> int:
    method = sys.argv[1]
    workdir = tempfile.mkdtemp(prefix="race-")
    path = os.path.join(workdir, "race.db")
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t(k TEXT UNIQUE, v INTEGER)")
    con.commit()
    con.close()
    barrier = threading.Barrier(THREADS)
    result = {"integrity": 0, "uncaught": 0, "locked": 0, "ignored": 0}
    threads = [threading.Thread(target=worker, args=(method, path, barrier, result, tid))
               for tid in range(THREADS)]
    started = time.perf_counter()
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed_ms = (time.perf_counter() - started) * 1000
    con = sqlite3.connect(path)
    rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
    con.close()
    os.remove(path)
    os.rmdir(workdir)
    print(json.dumps({
        "method": method, "threads": THREADS, "iterations": ITERS,
        "attempts": THREADS * ITERS, "integrity": result["integrity"],
        "uncaught": result["uncaught"], "locked": result["locked"],
        "ignored": result["ignored"], "rows": rows,
        "elapsed_ms": round(elapsed_ms, 1),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
