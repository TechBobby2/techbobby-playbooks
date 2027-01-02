#!/usr/bin/env python3
"""Experiment A driver: run one sqlite3 operation from a foreign thread.

    python3 op_driver.py <operation>
"""
from __future__ import annotations

import json
import sqlite3
import sys
import threading

from lab import fresh_db, mask_ids

OPS = [
    "execute", "executemany", "executescript", "cursor", "cursor_execute",
    "cursor_fetchone", "cursor_next", "cursor_close", "commit", "rollback", "close",
    "create_function", "create_aggregate", "backup", "blobopen", "iterdump",
    "set_authorizer", "set_progress_handler", "in_transaction", "total_changes",
    "isolation_level", "row_factory_set", "interrupt", "description", "rowcount",
]


def main() -> None:
    op = sys.argv[1]
    path = fresh_db(2)
    conn = sqlite3.connect(path)
    cur = conn.cursor()
    cur.execute("SELECT id, name FROM items ORDER BY id")
    self_conn = sqlite3.connect(":memory:")
    source_conn = conn

    def action():
        if op == "execute":
            return conn.execute("SELECT 1").fetchall()
        if op == "executemany":
            return conn.executemany("INSERT INTO items(name) VALUES (?)", [("x",)]).rowcount
        if op == "executescript":
            return conn.executescript("SELECT 1;")
        if op == "cursor":
            return conn.cursor()
        if op == "cursor_execute":
            return cur.execute("SELECT 2")
        if op == "cursor_fetchone":
            return cur.fetchone()
        if op == "cursor_next":
            return next(cur)
        if op == "cursor_close":
            return cur.close()
        if op == "commit":
            return conn.commit()
        if op == "rollback":
            return conn.rollback()
        if op == "close":
            return conn.close()
        if op == "create_function":
            return conn.create_function("f", 1, lambda value: value)
        if op == "create_aggregate":
            return conn.create_aggregate("agg", 1, object)
        if op == "backup":
            return conn.backup(self_conn)
        if op == "blobopen":
            return conn.blobopen("items", "name", 1, readonly=True)
        if op == "iterdump":
            return next(conn.iterdump())
        if op == "set_authorizer":
            return conn.set_authorizer(lambda *args: sqlite3.SQLITE_OK)
        if op == "set_progress_handler":
            return conn.set_progress_handler(lambda: 0, 10)
        if op == "in_transaction":
            return conn.in_transaction
        if op == "total_changes":
            return conn.total_changes
        if op == "isolation_level":
            return conn.isolation_level
        if op == "row_factory_set":
            conn.row_factory = sqlite3.Row
            return "set"
        if op == "interrupt":
            conn.interrupt()
            return "None"
        if op == "description":
            return [column[0] for column in cur.description]
        if op == "rowcount":
            return cur.rowcount
        raise SystemExit(f"unknown op {op!r}")

    outcome = {"kind": None, "exc_type": None, "message": None, "value": None}

    def worker():
        try:
            value = action()
        except Exception as exc:                                          # noqa: BLE001
            outcome["kind"] = "raised"
            outcome["exc_type"] = type(exc).__name__
            outcome["message"] = mask_ids(str(exc))
            return
        outcome["kind"] = "allowed"
        outcome["value"] = value if isinstance(value, (bool, int, str, list)) else type(value).__name__

    thread = threading.Thread(target=worker, name="worker-1")
    thread.start()
    thread.join()
    source_conn.close()
    print(json.dumps({"op": op, "outcome": outcome}, ensure_ascii=False))


if __name__ == "__main__":
    main()
