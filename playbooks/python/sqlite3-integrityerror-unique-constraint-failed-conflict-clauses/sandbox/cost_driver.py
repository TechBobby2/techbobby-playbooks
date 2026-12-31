#!/usr/bin/env python3
"""Cost of 100,000 upsert-shaped attempts with one in ten rows already present."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import time

METHODS = ("try_error", "select_insert", "or_ignore", "upsert", "or_replace")


def one(method: str, size: int, sync: str = "OFF") -> tuple[float, int]:
    workdir = tempfile.mkdtemp(prefix="cost-")
    path = os.path.join(workdir, "cost.db")
    con = sqlite3.connect(path, isolation_level=None)
    con.execute(f"PRAGMA synchronous = {sync}")
    con.execute("CREATE TABLE t(k INTEGER PRIMARY KEY, v TEXT)")
    con.execute("BEGIN")
    con.executemany("INSERT INTO t(k, v) VALUES (?, ?)",
                    [(i, "seed") for i in range(0, size, 10)])
    con.execute("COMMIT")
    rows = [(i, f"v{i}") for i in range(size)]
    started = time.perf_counter()
    con.execute("BEGIN")
    if method == "try_error":
        for key, value in rows:
            try:
                con.execute("INSERT INTO t(k, v) VALUES (?, ?)", (key, value))
            except sqlite3.IntegrityError:
                pass
    elif method == "select_insert":
        for key, value in rows:
            if con.execute("SELECT 1 FROM t WHERE k = ?", (key,)).fetchone() is None:
                con.execute("INSERT INTO t(k, v) VALUES (?, ?)", (key, value))
    elif method == "or_ignore":
        for key, value in rows:
            con.execute("INSERT OR IGNORE INTO t(k, v) VALUES (?, ?)", (key, value))
    elif method == "upsert":
        for key, value in rows:
            con.execute("INSERT INTO t(k, v) VALUES (?, ?) "
                        "ON CONFLICT(k) DO UPDATE SET v = excluded.v", (key, value))
    elif method == "or_replace":
        for key, value in rows:
            con.execute("INSERT OR REPLACE INTO t(k, v) VALUES (?, ?)", (key, value))
    con.execute("COMMIT")
    elapsed_ms = (time.perf_counter() - started) * 1000
    count = con.execute("SELECT count(*) FROM t").fetchone()[0]
    con.close()
    os.remove(path)
    os.rmdir(workdir)
    return elapsed_ms, count


def main() -> int:
    method = sys.argv[1]
    size = int(sys.argv[2])
    sync = sys.argv[3] if len(sys.argv) > 3 else "OFF"
    one(method, size, sync)                 # warm-up, not recorded
    record = {"method": method, "size": size, "sync": sync, "runs": []}
    for _ in range(5):
        ms, count = one(method, size, sync)
        record["runs"].append({"ms": round(ms, 3), "rows": count})
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
