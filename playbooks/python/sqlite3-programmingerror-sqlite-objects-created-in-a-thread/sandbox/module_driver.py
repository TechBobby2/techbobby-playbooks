#!/usr/bin/env python3
"""threadsafe_sqlite.py: run every check in a fresh interpreter, or the stress loop.

    python3 module_driver.py all
    python3 module_driver.py stress
"""
from __future__ import annotations

import gc
import json
import os
import queue
import sqlite3
import sys
import threading
import time

import threadsafe_sqlite as ts
from lab import fresh_db

CHECKS: list[tuple[str, object]] = []


def check(name: str):
    def wrap(function):
        CHECKS.append((name, function))
        return function
    return wrap


def affinity_error() -> sqlite3.ProgrammingError:
    path = fresh_db()
    conn = sqlite3.connect(path)
    box = {}

    def worker():
        try:
            conn.execute("SELECT 1")
        except sqlite3.ProgrammingError as exc:
            box["exc"] = exc

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    return box["exc"]


@check("classify_thread_affinity")
def _():
    exc = affinity_error()
    return ts.classify(exc) == "thread_affinity" and ts.is_thread_affinity(exc), \
        f"{type(exc).__name__} -> {ts.classify(exc)}"


@check("thread_ids_pair")
def _():
    created, current = ts.thread_ids(affinity_error())
    return (created != current and created > 0 and current > 0), \
        f"created!=current={created != current}"


@check("thread_ids_none")
def _():
    return ts.thread_ids(sqlite3.OperationalError("database is locked")) is None, "None"


@check("is_thread_affinity_false")
def _():
    return not ts.is_thread_affinity(sqlite3.OperationalError("database is locked")), "False"


@check("thread_message_prefix")
def _():
    return str(affinity_error()).startswith(ts.THREAD_MESSAGE), ts.THREAD_MESSAGE[:34]


@check("classify_closed_object")
def _():
    path = fresh_db()
    conn = sqlite3.connect(path)
    conn.close()
    try:
        conn.execute("SELECT 1")
    except sqlite3.ProgrammingError as exc:
        return ts.classify(exc) == "closed_object", ts.classify(exc)
    return False, "no error"


@check("classify_transaction_state_commit")
def _():
    conn = sqlite3.connect(fresh_db(), isolation_level=None)
    try:
        conn.execute("COMMIT")
        return False, "no error"
    except sqlite3.OperationalError as exc:
        return ts.classify(exc) == "transaction_state", f"{exc} -> {ts.classify(exc)}"
    finally:
        conn.close()


@check("classify_transaction_state_begin")
def _():
    conn = sqlite3.connect(fresh_db(), isolation_level=None)
    try:
        conn.execute("BEGIN")
        try:
            conn.execute("BEGIN")
            return False, "no error"
        except sqlite3.OperationalError as exc:
            return ts.classify(exc) == "transaction_state", f"{exc} -> {ts.classify(exc)}"
        finally:
            if conn.in_transaction:
                conn.rollback()
    finally:
        conn.close()


@check("classify_transaction_state_database_error")
def _():
    exc = sqlite3.DatabaseError("cannot start a transaction within a transaction")
    return ts.classify(exc) == "transaction_state", ts.classify(exc)


@check("classify_database_locked")
def _():
    exc = sqlite3.OperationalError("database is locked")
    return ts.classify(exc) == "database_locked", ts.classify(exc)


@check("classify_api_misuse")
def _():
    exc = sqlite3.InterfaceError("bad parameter or other API misuse")
    return ts.classify(exc) == "api_misuse", ts.classify(exc)


@check("classify_recursive_cursor")
def _():
    exc = sqlite3.ProgrammingError("Recursive use of cursors not allowed.")
    return ts.classify(exc) == "recursive_cursor", ts.classify(exc)


@check("classify_other")
def _():
    return ts.classify(ValueError("x")) == "other", ts.classify(ValueError("x"))


@check("threadlocal_same_thread_same_conn")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    same = db.connection() is db.connection()
    db.close_all()
    return same, f"same={same} opened={db.opened}"


@check("threadlocal_two_threads_two_conns")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    conns = []
    def worker():
        conns.append(db.connection())
    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    main_conn = db.connection()
    distinct = len({id(conn) for conn in conns}) == 2 and all(
        conn is not main_conn for conn in conns)
    db.close_all()
    return (distinct and db.opened == 3), f"opened={db.opened} distinct={distinct}"


@check("threadlocal_query")
def _():
    db = ts.ThreadLocalConnection(fresh_db(2))
    rows = db.query("SELECT name FROM items ORDER BY id")
    db.close_all()
    return rows == [("s0",), ("s1",)], f"rows={len(rows)}"


@check("threadlocal_run_rowcount")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    count = db.run("INSERT INTO items(name) VALUES (?)", ("x",))
    db.close_all()
    return count == 1, f"rowcount={count}"


@check("threadlocal_transaction_commit")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    with db.transaction() as conn:
        conn.execute("INSERT INTO items(name) VALUES ('x')")
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close_all()
    return rows == 1, f"rows={rows}"


@check("threadlocal_transaction_rollback")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('x')")
            raise ValueError("boom")
    except ValueError:
        pass
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close_all()
    return rows == 0, f"rows={rows}"


@check("threadlocal_close_thread_conn")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    first = db.connection()
    db.close()
    second = db.connection()
    db.close_all()
    return (first is not second and db.opened == 2), f"opened={db.opened} new={first is not second}"


@check("threadlocal_close_all_count")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    db.connection()
    def worker():
        db.connection()
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    closed = db.close_all()
    return (closed, db.opened, db.open_count()) == (1, 2, 0), \
        f"closed={closed} opened={db.opened} alive={db.open_count()}"


@check("threadlocal_close_all_twice")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    db.connection()
    first = db.close_all()
    second = db.close_all()
    return (first, second) == (1, 0), f"{first},{second}"


@check("threadlocal_after_close_all_reopens")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    db.connection()
    db.close_all()
    rows = db.query("SELECT 1")
    db.close_all()
    return rows == [(1,)], f"rows={rows}"


@check("threadlocal_concurrent_increments")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    def worker():
        for _ in range(50):
            db.run("INSERT INTO items(name) VALUES ('t')")
    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close_all()
    return rows == 200, f"rows={rows} opened={db.opened}"


@check("threadlocal_kwargs_forwarded")
def _():
    db = ts.ThreadLocalConnection(fresh_db(), timeout=7.5)
    conn = db.connection()
    busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    db.close_all()
    return busy == 7500, f"busy_timeout={busy}"


@check("threadlocal_check_same_thread_default_false")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    value = db.kwargs.get("check_same_thread")
    db.close_all()
    return value is False, f"check_same_thread={value}"


@check("threadlocal_custom_kwargs_preserved")
def _():
    db = ts.ThreadLocalConnection(fresh_db(), check_same_thread=True)
    value = db.kwargs.get("check_same_thread")
    db.close_all()
    return value is True, f"check_same_thread={value}"


@check("locked_same_thread_query")
def _():
    db = ts.LockedConnection(fresh_db(2))
    rows = db.query("SELECT count(*) FROM items")
    db.close()
    return rows == [(2,)], f"rows={rows}"


@check("locked_cross_thread_query")
def _():
    db = ts.LockedConnection(fresh_db(2))
    box = {}
    def worker():
        box["rows"] = db.query("SELECT count(*) FROM items")
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    db.close()
    return box["rows"] == [(2,)], f"rows={box['rows']}"


@check("locked_run_rowcount")
def _():
    db = ts.LockedConnection(fresh_db())
    count = db.run("INSERT INTO items(name) VALUES ('x')")
    db.close()
    return count == 1, f"rowcount={count}"


@check("locked_transaction_commit")
def _():
    db = ts.LockedConnection(fresh_db())
    with db.transaction() as conn:
        conn.execute("INSERT INTO items(name) VALUES ('x')")
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close()
    return rows == 1, f"rows={rows}"


@check("locked_transaction_rollback")
def _():
    db = ts.LockedConnection(fresh_db())
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('x')")
            raise ValueError("boom")
    except ValueError:
        pass
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close()
    return rows == 0, f"rows={rows}"


@check("locked_transaction_serializes")
def _():
    db = ts.LockedConnection(fresh_db())
    order: list[str] = []
    entered = threading.Event()
    attempted = threading.Event()
    def first():
        with db.transaction() as conn:
            order.append("first-enter")
            conn.execute("INSERT INTO items(name) VALUES ('a')")
            entered.set()
            attempted.wait()
            order.append("first-exit")
    def second():
        entered.wait()
        attempted.set()
        with db.transaction() as conn:
            order.append("second-enter")
            conn.execute("INSERT INTO items(name) VALUES ('b')")
    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close()
    return (order == ["first-enter", "first-exit", "second-enter"] and rows == 2), \
        f"order={order} rows={rows}"


@check("locked_query_materialized")
def _():
    db = ts.LockedConnection(fresh_db(2))
    rows = db.query("SELECT name FROM items ORDER BY id")
    db.close()
    return rows == [("s0",), ("s1",)], f"rows={len(rows)}"


@check("locked_closed_is_classified")
def _():
    db = ts.LockedConnection(fresh_db())
    db.close()
    try:
        db.query("SELECT 1")
    except sqlite3.ProgrammingError as exc:
        return ts.classify(exc) == "closed_object", ts.classify(exc)
    return False, "no error"


@check("locked_owner_recorded")
def _():
    db = ts.LockedConnection(fresh_db())
    owner = db.owner == threading.get_ident()
    db.close()
    return owner, f"owner={owner}"


@check("locked_reentrant_transaction")
def _():
    db = ts.LockedConnection(fresh_db())
    with db.transaction() as conn:
        conn.execute("INSERT INTO items(name) VALUES ('a')")
        with db.transaction() as inner:
            inner.execute("INSERT INTO items(name) VALUES ('b')")
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close()
    return rows == 2, f"rows={rows}"


@check("locked_concurrent_increments")
def _():
    db = ts.LockedConnection(fresh_db())
    def worker():
        for _ in range(50):
            db.run("INSERT INTO items(name) VALUES ('t')")
    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    rows = db.query("SELECT count(*) FROM items")[0][0]
    db.close()
    return rows == 200, f"rows={rows}"


@check("connect_factory_threadlocal")
def _():
    db = ts.connect(fresh_db(), "threadlocal")
    kind = type(db).__name__
    db.close_all()
    return kind == "ThreadLocalConnection", kind


@check("connect_factory_locked")
def _():
    db = ts.connect(fresh_db(), "locked")
    kind = type(db).__name__
    db.close()
    return kind == "LockedConnection", kind


@check("connect_factory_bad_mode")
def _():
    try:
        ts.connect(fresh_db(), "shared")
    except ValueError as exc:
        return "unknown mode" in str(exc), f"ValueError: {exc}"
    return False, "no error"


@check("threadlocal_memory_is_per_thread")
def _():
    db = ts.ThreadLocalConnection(":memory:")
    db.run("CREATE TABLE t(x INTEGER)")
    db.run("INSERT INTO t(x) VALUES (1)")
    box = {}
    def worker():
        try:
            box["rows"] = db.query("SELECT count(*) FROM t")[0][0]
        except sqlite3.OperationalError as exc:
            box["rows"] = type(exc).__name__
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    db.close_all()
    return box["rows"] == "OperationalError", f"other_thread={box['rows']}"


@check("locked_memory_is_shared")
def _():
    db = ts.LockedConnection(":memory:")
    db.run("CREATE TABLE t(x INTEGER)")
    db.run("INSERT INTO t(x) VALUES (1)")
    box = {}
    def worker():
        box["rows"] = db.query("SELECT count(*) FROM t")[0][0]
    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    db.close()
    return box["rows"] == 1, f"other_thread={box['rows']}"


@check("locked_queue_fair_handoff")
def _():
    # A queue worker with a LockedConnection hands results back to the caller thread.
    db = ts.LockedConnection(fresh_db())
    requests: queue.Queue = queue.Queue()
    replies: queue.Queue = queue.Queue()
    def server():
        while True:
            sql = requests.get()
            if sql is None:
                return
            replies.put(db.query(sql))
    thread = threading.Thread(target=server)
    thread.start()
    requests.put("SELECT 42")
    value = replies.get()
    requests.put(None)
    thread.join()
    db.close()
    return value == [(42,)], f"rows={value}"


@check("locked_nested_outer_rollback")
def _():
    db = ts.LockedConnection(fresh_db())
    try:
        try:
            with db.transaction() as conn:
                conn.execute("INSERT INTO items(name) VALUES ('outer')")
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                db.run("INSERT INTO items(name) VALUES ('run')")
                raise ValueError("outer")
        except ValueError:
            pass
        rows = db.query("SELECT count(*) FROM items")[0][0]
        return rows == 0, f"rows={rows}"
    finally:
        db.close()


@check("threadlocal_nested_outer_rollback")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    try:
        try:
            with db.transaction() as conn:
                conn.execute("INSERT INTO items(name) VALUES ('outer')")
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                db.run("INSERT INTO items(name) VALUES ('run')")
                raise ValueError("outer")
        except ValueError:
            pass
        rows = db.query("SELECT count(*) FROM items")[0][0]
        return rows == 0, f"rows={rows}"
    finally:
        db.close_all()


@check("locked_run_inside_transaction_rolls_back")
def _():
    db = ts.LockedConnection(fresh_db())
    try:
        try:
            with db.transaction():
                db.run("INSERT INTO items(name) VALUES ('x')")
                raise ValueError("boom")
        except ValueError:
            pass
        rows = db.query("SELECT count(*) FROM items")[0][0]
        return rows == 0, f"rows={rows}"
    finally:
        db.close()


@check("threadlocal_run_inside_transaction_rolls_back")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    try:
        try:
            with db.transaction():
                db.run("INSERT INTO items(name) VALUES ('x')")
                raise ValueError("boom")
        except ValueError:
            pass
        rows = db.query("SELECT count(*) FROM items")[0][0]
        return rows == 0, f"rows={rows}"
    finally:
        db.close_all()


@check("locked_nested_inner_rollback")
def _():
    db = ts.LockedConnection(fresh_db())
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('outer')")
            try:
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                    raise ValueError("inner")
            except ValueError:
                pass
        rows = db.query("SELECT name FROM items ORDER BY id")
        return rows == [("outer",)], f"rows={rows}"
    finally:
        db.close()


@check("threadlocal_nested_inner_rollback")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('outer')")
            try:
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                    raise ValueError("inner")
            except ValueError:
                pass
        rows = db.query("SELECT name FROM items ORDER BY id")
        return rows == [("outer",)], f"rows={rows}"
    finally:
        db.close_all()


def inner_conflict(make) -> tuple[bool, str]:
    path = fresh_db()
    db = make(path)
    try:
        db.run("CREATE UNIQUE INDEX items_name_unique ON items(name)")
        db.run("INSERT INTO items(name) VALUES ('dup')")
        caught = ""
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('outer')")
            try:
                with db.transaction() as inner:
                    inner.execute("INSERT OR ROLLBACK INTO items(name) VALUES ('dup')")
            except sqlite3.IntegrityError as exc:
                caught = str(exc)
        rows = db.query("SELECT name FROM items ORDER BY id")
        ok = caught.startswith("UNIQUE constraint failed") and rows == [("dup",)]
        return ok, f"{caught}; rows={[row[0] for row in rows]}"
    finally:
        if hasattr(db, "close_all"):
            db.close_all()
        else:
            db.close()


@check("locked_inner_conflict_keeps_original_error")
def _():
    return inner_conflict(lambda path: ts.LockedConnection(path))


@check("threadlocal_inner_conflict_keeps_original_error")
def _():
    return inner_conflict(lambda path: ts.ThreadLocalConnection(path))


@check("threadlocal_releases_dead_threads")
def _():
    db = ts.ThreadLocalConnection(fresh_db())
    before = len(os.listdir("/proc/self/fd"))
    def worker():
        db.query("SELECT 1")
    threads = [threading.Thread(target=worker) for _ in range(200)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    gc.collect()
    alive = db.open_count()
    closed = db.close_all()
    after = len(os.listdir("/proc/self/fd"))
    ok = db.opened == 200 and alive == 0 and closed == 0 and after <= before
    return ok, f"opened={db.opened} alive={alive} closed={closed} fds={before}->{after}"


def commit_failure(make) -> tuple[bool, str]:
    path = fresh_db()
    db = make(path)
    reader = sqlite3.connect(path)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM items").fetchall()
    conn = None
    error = ""
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('x')")
    except sqlite3.OperationalError as exc:
        error = str(exc)
    open_after = conn.in_transaction if conn is not None else True
    reader.rollback()
    reader.close()
    rows = db.query("SELECT count(*) FROM items")[0][0]
    if hasattr(db, "close_all"):
        db.close_all()
    else:
        db.close()
    ok = error == "database is locked" and open_after is False and rows == 0
    return ok, f"{error}; in_transaction={open_after}; rows={rows}"


@check("locked_commit_failure_rolls_back")
def _():
    ok, result = commit_failure(lambda path: ts.LockedConnection(path, timeout=0))
    return ok, result


@check("threadlocal_commit_failure_rolls_back")
def _():
    ok, result = commit_failure(lambda path: ts.ThreadLocalConnection(path, timeout=0))
    return ok, result


@check("locked_rejects_autocommit_true")
def _():
    try:
        ts.LockedConnection(fresh_db(), autocommit=True)
    except ValueError as exc:
        return ("autocommit=True is not supported" in str(exc),
                "ValueError: autocommit=True is not supported")
    return False, "no error"


@check("threadlocal_rejects_autocommit_true")
def _():
    try:
        ts.ThreadLocalConnection(fresh_db(), autocommit=True)
    except ValueError as exc:
        return ("autocommit=True is not supported" in str(exc),
                "ValueError: autocommit=True is not supported")
    return False, "no error"


@check("autocommit_true_rollback_noop")
def _():
    conn = sqlite3.connect(fresh_db(), autocommit=True)
    try:
        conn.execute("BEGIN")
        conn.execute("INSERT INTO items(name) VALUES ('x')")
        conn.rollback()
        still = conn.in_transaction
        rows = conn.execute("SELECT count(*) FROM items").fetchone()[0]
        return (still and rows == 1), f"in_transaction={still} rows={rows} after rollback()"
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.close()


def run_all() -> None:
    results = {}
    for name, function in CHECKS:
        try:
            ok, result = function()
        except Exception as exc:                                          # noqa: BLE001
            ok, result = False, f"{type(exc).__name__}: {exc}"
        results[name] = {"ok": bool(ok), "result": str(result)}
    print(json.dumps({"checks": results}, ensure_ascii=False))


def run_stress() -> None:
    path = fresh_db()
    db = ts.ThreadLocalConnection(path)
    rounds, threads, ops = 30, 4, 100
    errors = 0

    def worker():
        nonlocal errors
        for _ in range(rounds):
            for _ in range(ops):
                try:
                    db.run("INSERT INTO items(name) VALUES ('s')")
                    db.query("SELECT count(*) FROM items")
                except sqlite3.Error:
                    errors += 1

    started = time.perf_counter()
    pool = [threading.Thread(target=worker) for _ in range(threads)]
    for thread in pool:
        thread.start()
    for thread in pool:
        thread.join()
    wall_ms = (time.perf_counter() - started) * 1000.0
    closed = db.close_all()
    check_conn = sqlite3.connect(path)
    rows = check_conn.execute("SELECT count(*) FROM items").fetchone()[0]
    check_conn.close()
    print(json.dumps({"rounds": rounds, "threads": threads, "ops": ops,
                      "calls": rounds * threads * ops, "errors": errors,
                      "wall_ms": round(wall_ms, 1), "rows": rows, "closed": closed,
                      "opened": db.opened}, ensure_ascii=False))


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "all"
    if mode == "all":
        run_all()
    elif mode == "stress":
        run_stress()
    else:
        raise SystemExit(f"unknown mode {mode!r}")


if __name__ == "__main__":
    main()
