#!/usr/bin/env python3
"""Edge cases around the thread guard, one per fresh interpreter.

    python3 edges_driver.py <case>
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import threadsafe_sqlite as ts
from lab import fresh_db

CASES = [
    "close_other_thread", "interrupt_other_thread", "in_transaction_other_thread",
    "description_other_thread", "created_in_worker_used_in_main", "created_and_used_in_worker",
    "flag_close_other_thread", "with_enter_main_exit_worker", "asyncio_to_thread_default_conn",
    "threadpool_worker_reuse_threadlocal", "execute_after_close", "cursor_execute_after_close",
    "main_cursor_used_in_worker", "row_factory_other_thread", "create_function_other_thread",
    "nested_with_same_thread", "memory_flag_shared", "flag_cursor_used_in_worker",
]


def in_thread(function):
    box = {}
    def runner():
        try:
            box["value"] = function()
            box["error"] = None
        except Exception as exc:                                          # noqa: BLE001
            box["error"] = exc
    thread = threading.Thread(target=runner)
    thread.start()
    thread.join()
    return box


def tag(exc: BaseException) -> str:
    return ts.classify(exc)


def main() -> None:
    case = sys.argv[1]
    path = fresh_db(2)
    conn = sqlite3.connect(path)
    cursor = conn.cursor()
    cursor.execute("SELECT id, name FROM items ORDER BY id")
    box: dict = {}

    if case == "close_other_thread":
        result = in_thread(conn.close)
        box = f"{type(result['error']).__name__}: {tag(result['error'])}"
    elif case == "interrupt_other_thread":
        result = in_thread(conn.interrupt)
        box = f"allowed: {result['value']}"
    elif case == "in_transaction_other_thread":
        result = in_thread(lambda: conn.in_transaction)
        box = f"allowed: {result['value']}"
    elif case == "description_other_thread":
        result = in_thread(lambda: [column[0] for column in cursor.description])
        box = f"allowed: {result['value']}"
    elif case == "created_in_worker_used_in_main":
        worker_conn: dict = {}
        def create():
            worker_conn["conn"] = sqlite3.connect(path)
            worker_conn["ident"] = threading.get_ident()
        thread = threading.Thread(target=create)
        thread.start()
        thread.join()
        try:
            worker_conn["conn"].execute("SELECT 1")
            box = "allowed"
        except sqlite3.ProgrammingError as exc:
            created, current = ts.thread_ids(exc)
            box = (f"{tag(exc)}: created_was_worker={created == worker_conn['ident']} "
                   f"current_was_main={current == threading.get_ident()}")
    elif case == "created_and_used_in_worker":
        result = in_thread(lambda: sqlite3.connect(path).execute(
            "SELECT count(*) FROM items").fetchone()[0])
        box = f"allowed: {result['value']}"
    elif case == "flag_close_other_thread":
        shared = sqlite3.connect(path, check_same_thread=False)
        result = in_thread(shared.close)
        box = f"allowed: closed={result['error'] is None}"
    elif case == "with_enter_main_exit_worker":
        try:
            conn.__enter__()
            result = in_thread(lambda: conn.__exit__(None, None, None))
            if result["error"] is not None:
                box = f"{type(result['error']).__name__}: {tag(result['error'])}"
            else:
                box = "allowed"
        finally:
            pass
    elif case == "asyncio_to_thread_default_conn":
        try:
            asyncio.run(asyncio.to_thread(lambda: conn.execute("SELECT 1").fetchall()))
            box = "allowed"
        except sqlite3.ProgrammingError as exc:
            box = f"{type(exc).__name__}: {tag(exc)}"
    elif case == "threadpool_worker_reuse_threadlocal":
        db = ts.ThreadLocalConnection(path)
        ids = []
        def task():
            ids.append(id(db.connection()))
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(task).result()
            pool.submit(task).result()
        box = f"allowed: same_conn={ids[0] == ids[1]} opened={db.opened}"
        db.close_all()
    elif case == "execute_after_close":
        conn.close()
        try:
            conn.execute("SELECT 1")
            box = "allowed"
        except sqlite3.ProgrammingError as exc:
            box = f"{type(exc).__name__}: {tag(exc)}"
    elif case == "cursor_execute_after_close":
        conn.close()
        try:
            cursor.execute("SELECT 1")
            box = "allowed"
        except sqlite3.ProgrammingError as exc:
            box = f"{type(exc).__name__}: {tag(exc)}"
    elif case == "main_cursor_used_in_worker":
        result = in_thread(lambda: cursor.fetchone())
        box = f"{type(result['error']).__name__}: {tag(result['error'])}"
    elif case == "row_factory_other_thread":
        def assign():
            conn.row_factory = sqlite3.Row
            return "set"
        result = in_thread(assign)
        box = f"allowed: {result['value']}"
    elif case == "create_function_other_thread":
        result = in_thread(lambda: conn.create_function("f", 1, lambda value: value))
        box = f"{type(result['error']).__name__}: {tag(result['error'])}"
    elif case == "nested_with_same_thread":
        with conn:
            conn.execute("INSERT INTO items(name) VALUES ('a')")
            with conn:
                conn.execute("INSERT INTO items(name) VALUES ('b')")
        rows = conn.execute("SELECT count(*) FROM items").fetchone()[0]
        box = f"allowed: rows={rows}"
    elif case == "memory_flag_shared":
        shared = sqlite3.connect(":memory:", check_same_thread=False)
        shared.execute("CREATE TABLE t(x INTEGER)")
        shared.execute("INSERT INTO t(x) VALUES (1)")
        result = in_thread(lambda: shared.execute("SELECT count(*) FROM t").fetchone()[0])
        box = f"allowed: rows={result['value']}"
    elif case == "flag_cursor_used_in_worker":
        shared = sqlite3.connect(path, check_same_thread=False)
        shared_cursor = shared.cursor()
        shared_cursor.execute("SELECT count(*) FROM items")
        result = in_thread(lambda: shared_cursor.fetchone()[0])
        box = f"allowed: rows={result['value']}"
    else:
        raise SystemExit(f"unknown case {case!r}")

    conn.close()
    print(json.dumps({"case": case, "result": box}, ensure_ascii=False))


if __name__ == "__main__":
    main()
