#!/usr/bin/env python3
"""Experiment B driver: what one connection shared across threads does.

    python3 shared_driver.py <case>
"""
from __future__ import annotations

import json
import sqlite3
import sys
import threading

from lab import fresh_db

CASES = [
    "cross_thread_write", "commit_commits_other", "rollback_undoes_other",
    "begin_nested", "autocommit_rollback", "cursor_hijack", "with_block_commit",
    "with_block_raise", "locked_two_threads", "threadlocal_isolation",
]


def count(conn) -> int:
    cursor = conn.execute("SELECT count(*) FROM items")
    value = cursor.fetchone()[0]
    cursor.close()
    return value


def main() -> None:
    case = sys.argv[1]
    path = fresh_db(2)
    result: dict = {}

    if case == "cross_thread_write":
        conn = sqlite3.connect(path, check_same_thread=False)

        def worker():
            conn.execute("INSERT INTO items(name) VALUES ('B')")
            conn.commit()

        thread = threading.Thread(target=worker)
        thread.start()
        thread.join()
        result = {"rows": count(conn)}

    elif case == "commit_commits_other":
        conn = sqlite3.connect(path, check_same_thread=False)
        inserted = threading.Event()
        committed = threading.Event()
        seen: dict = {}

        def writer():
            conn.execute("INSERT INTO items(name) VALUES ('A')")
            seen["in_transaction_before"] = conn.in_transaction
            inserted.set()
            committed.wait()
            seen["in_transaction_after"] = conn.in_transaction

        def committer():
            inserted.wait()
            conn.execute("INSERT INTO items(name) VALUES ('B')")
            conn.commit()
            committed.set()

        first = threading.Thread(target=writer)
        second = threading.Thread(target=committer)
        first.start()
        second.start()
        first.join()
        second.join()
        result = {"rows": count(conn), **seen}

    elif case == "rollback_undoes_other":
        conn = sqlite3.connect(path, check_same_thread=False)
        inserted = threading.Event()
        rolled = threading.Event()

        def writer():
            conn.execute("INSERT INTO items(name) VALUES ('A')")
            inserted.set()
            rolled.wait()

        def rollbacker():
            inserted.wait()
            conn.rollback()
            rolled.set()

        first = threading.Thread(target=writer)
        second = threading.Thread(target=rollbacker)
        first.start()
        second.start()
        first.join()
        second.join()
        result = {"rows": count(conn)}

    elif case == "begin_nested":
        conn = sqlite3.connect(path, check_same_thread=False)
        inserted = threading.Event()
        done = threading.Event()
        outcome: dict = {}

        def writer():
            conn.execute("INSERT INTO items(name) VALUES ('A')")
            inserted.set()
            done.wait()

        def beginner():
            inserted.wait()
            try:
                conn.execute("BEGIN")
                outcome["result"] = "accepted"
            except sqlite3.Error as exc:
                outcome["result"] = f"{type(exc).__name__}: {exc}"
            done.set()

        first = threading.Thread(target=writer)
        second = threading.Thread(target=beginner)
        first.start()
        second.start()
        first.join()
        second.join()
        result = outcome

    elif case == "autocommit_rollback":
        conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        inserted = threading.Event()
        rolled = threading.Event()
        seen: dict = {}

        def writer():
            conn.execute("INSERT INTO items(name) VALUES ('A')")
            seen["in_transaction"] = conn.in_transaction
            inserted.set()
            rolled.wait()

        def rollbacker():
            inserted.wait()
            conn.rollback()
            rolled.set()

        first = threading.Thread(target=writer)
        second = threading.Thread(target=rollbacker)
        first.start()
        second.start()
        first.join()
        second.join()
        result = {"rows": count(conn), **seen}

    elif case == "cursor_hijack":
        conn = sqlite3.connect(path, check_same_thread=False)
        cursor = conn.cursor()
        executed = threading.Event()
        hijacked = threading.Event()
        seen: dict = {}

        def reader():
            cursor.execute("SELECT name FROM items ORDER BY id")
            seen["first"] = cursor.fetchone()[0]
            executed.set()
            hijacked.wait()
            seen["second"] = cursor.fetchone()[0]

        def other():
            executed.wait()
            cursor.execute("SELECT 'X'")
            hijacked.set()

        first = threading.Thread(target=reader)
        second = threading.Thread(target=other)
        first.start()
        second.start()
        first.join()
        second.join()
        result = seen

    elif case == "with_block_commit":
        conn = sqlite3.connect(path, check_same_thread=False)
        entered = threading.Event()
        committed = threading.Event()

        def block_user():
            with conn:
                conn.execute("INSERT INTO items(name) VALUES ('A')")
                entered.set()
                committed.wait()

        def committer():
            entered.wait()
            conn.execute("INSERT INTO items(name) VALUES ('B')")
            conn.commit()
            committed.set()

        first = threading.Thread(target=block_user)
        second = threading.Thread(target=committer)
        first.start()
        second.start()
        first.join()
        second.join()
        result = {"rows": count(conn)}

    elif case == "with_block_raise":
        conn = sqlite3.connect(path, check_same_thread=False)
        entered = threading.Event()
        committed = threading.Event()
        seen: dict = {}

        def block_user():
            try:
                with conn:
                    conn.execute("INSERT INTO items(name) VALUES ('A')")
                    entered.set()
                    committed.wait()
                    raise ValueError("boom")
            except ValueError:
                seen["raised"] = True

        def committer():
            entered.wait()
            conn.execute("INSERT INTO items(name) VALUES ('B')")
            conn.commit()
            committed.set()

        first = threading.Thread(target=block_user)
        second = threading.Thread(target=committer)
        first.start()
        second.start()
        first.join()
        second.join()
        result = {"rows": count(conn), **seen}

    elif case == "locked_two_threads":
        conn = sqlite3.connect(path, check_same_thread=False)
        lock = threading.Lock()
        entered = threading.Event()
        attempted = threading.Event()

        def first_worker():
            with lock:
                conn.execute("INSERT INTO items(name) VALUES ('A')")
                entered.set()
                attempted.wait()
                conn.commit()

        def second_worker():
            entered.wait()
            attempted.set()
            with lock:
                conn.execute("INSERT INTO items(name) VALUES ('B')")
                conn.commit()

        first = threading.Thread(target=first_worker)
        second = threading.Thread(target=second_worker)
        first.start()
        second.start()
        first.join()
        second.join()
        result = {"rows": count(conn)}

    elif case == "threadlocal_isolation":
        inserted = threading.Event()
        release = threading.Event()
        done = threading.Event()
        seen: dict = {}

        def writer():
            first_conn = sqlite3.connect(path)
            first_conn.execute("INSERT INTO items(name) VALUES ('A')")
            inserted.set()
            release.wait()
            first_conn.commit()
            done.set()
            first_conn.close()

        def reader():
            second_conn = sqlite3.connect(path)
            second_conn.execute("PRAGMA busy_timeout=5000")
            inserted.wait()
            seen["before_commit"] = count(second_conn)
            release.set()
            done.wait()
            seen["after_commit"] = count(second_conn)
            second_conn.close()

        first = threading.Thread(target=writer)
        second = threading.Thread(target=reader)
        first.start()
        second.start()
        first.join()
        second.join()
        result = seen

    else:
        raise SystemExit(f"unknown case {case!r}")

    print(json.dumps({"case": case, "result": result}, ensure_ascii=False))


if __name__ == "__main__":
    main()
