from __future__ import annotations

import gc
import sqlite3
import threading

import pytest

import threadsafe_sqlite as ts


def make_db(tmp_path, rows: int = 0) -> str:
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = str(tmp_path / "app.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT)")
    conn.executemany("INSERT INTO items(name) VALUES (?)",
                     [(f"s{index}",) for index in range(rows)])
    conn.commit()
    conn.close()
    return path


def real_affinity_error(path: str) -> sqlite3.ProgrammingError:
    conn = sqlite3.connect(path)
    box: dict = {}

    def worker():
        try:
            conn.execute("SELECT 1")
        except sqlite3.ProgrammingError as exc:
            box["exc"] = exc

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    conn.close()
    return box["exc"]


def test_classify_thread_affinity(tmp_path):
    exc = real_affinity_error(make_db(tmp_path))
    assert ts.is_thread_affinity(exc)
    assert ts.classify(exc) == "thread_affinity"
    created, current = ts.thread_ids(exc)
    assert created != current and current > 0


def test_classify_other_errors():
    assert ts.classify(sqlite3.OperationalError("database is locked")) == "database_locked"
    assert ts.classify(sqlite3.OperationalError(
        "cannot start a transaction within a transaction")) == "transaction_state"
    assert ts.classify(sqlite3.OperationalError(
        "cannot commit - no transaction is active")) == "transaction_state"
    assert ts.classify(sqlite3.DatabaseError(
        "cannot start a transaction within a transaction")) == "transaction_state"
    assert ts.classify(sqlite3.InterfaceError(
        "bad parameter or other API misuse")) == "api_misuse"
    assert ts.classify(sqlite3.ProgrammingError(
        "Recursive use of cursors not allowed.")) == "recursive_cursor"
    assert ts.classify(sqlite3.ProgrammingError(
        "Cannot operate on a closed cursor.")) == "closed_object"
    assert ts.classify(ValueError("x")) == "other"


def test_classify_transaction_state_real_errors(tmp_path):
    path = make_db(tmp_path)
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        with pytest.raises(sqlite3.OperationalError) as caught:
            conn.execute("COMMIT")
        assert str(caught.value) == "cannot commit - no transaction is active"
        assert ts.classify(caught.value) == "transaction_state"
        conn.execute("BEGIN")
        with pytest.raises(sqlite3.OperationalError) as caught:
            conn.execute("BEGIN")
        assert str(caught.value) == "cannot start a transaction within a transaction"
        assert ts.classify(caught.value) == "transaction_state"
    finally:
        if conn.in_transaction:
            conn.rollback()
        conn.close()


def test_thread_ids_none_for_other_error():
    assert ts.thread_ids(sqlite3.OperationalError("database is locked")) is None


def test_threadlocal_query_and_run(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path, 2))
    try:
        assert db.query("SELECT count(*) FROM items") == [(2,)]
        assert db.run("INSERT INTO items(name) VALUES ('x')") == 1
        assert db.query("SELECT count(*) FROM items") == [(3,)]
    finally:
        db.close_all()


def test_threadlocal_two_threads_two_connections(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path))
    conns = []

    def worker():
        conn = db.connection()
        conns.append(conn)
        db.run("INSERT INTO items(name) VALUES ('t')")

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    db.close_all()
    assert len({id(conn) for conn in conns}) == 2
    assert db.opened == 2


def test_threadlocal_transaction_rollback(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path))
    try:
        with pytest.raises(ValueError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO items(name) VALUES ('x')")
                raise ValueError("boom")
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        db.close_all()


def test_threadlocal_close_all_reopens(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path, 1))
    assert db.query("SELECT count(*) FROM items") == [(1,)]
    assert db.close_all() == 1
    assert db.close_all() == 0
    assert db.query("SELECT count(*) FROM items") == [(1,)]
    db.close_all()


def test_threadlocal_concurrent_increments(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path))

    def worker():
        for _ in range(25):
            db.run("INSERT INTO items(name) VALUES ('t')")

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert db.query("SELECT count(*) FROM items") == [(100,)]
    db.close_all()


def test_locked_cross_thread_query(tmp_path):
    db = ts.LockedConnection(make_db(tmp_path, 2))
    box = {}

    def worker():
        box["rows"] = db.query("SELECT count(*) FROM items")

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    db.close()
    assert box["rows"] == [(2,)]


def test_locked_transaction_rollback(tmp_path):
    db = ts.LockedConnection(make_db(tmp_path))
    try:
        with pytest.raises(ValueError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO items(name) VALUES ('x')")
                raise ValueError("boom")
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        db.close()


def test_locked_transaction_serializes(tmp_path):
    db = ts.LockedConnection(make_db(tmp_path))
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
    assert order == ["first-enter", "first-exit", "second-enter"]
    assert db.query("SELECT count(*) FROM items") == [(2,)]
    db.close()


def test_locked_closed_query_is_classified(tmp_path):
    db = ts.LockedConnection(make_db(tmp_path))
    db.close()
    with pytest.raises(sqlite3.ProgrammingError) as caught:
        db.query("SELECT 1")
    assert ts.classify(caught.value) == "closed_object"


def test_connect_factory(tmp_path):
    local = ts.connect(make_db(tmp_path / "a"), "threadlocal")
    locked = ts.connect(make_db(tmp_path / "b"), "locked")
    assert isinstance(local, ts.ThreadLocalConnection)
    assert isinstance(locked, ts.LockedConnection)
    local.close_all()
    locked.close()
    with pytest.raises(ValueError):
        ts.connect(make_db(tmp_path / "c"), "shared")


def test_locked_nested_transaction_outer_rollback(tmp_path):
    db = ts.LockedConnection(make_db(tmp_path))
    try:
        with pytest.raises(ValueError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO items(name) VALUES ('outer')")
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                db.run("INSERT INTO items(name) VALUES ('run')")
                raise ValueError("outer")
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        db.close()


def test_threadlocal_nested_transaction_outer_rollback(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path))
    try:
        with pytest.raises(ValueError):
            with db.transaction() as conn:
                conn.execute("INSERT INTO items(name) VALUES ('outer')")
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                db.run("INSERT INTO items(name) VALUES ('run')")
                raise ValueError("outer")
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        db.close_all()


def test_locked_run_inside_transaction_rolls_back(tmp_path):
    db = ts.LockedConnection(make_db(tmp_path))
    try:
        with pytest.raises(ValueError):
            with db.transaction():
                db.run("INSERT INTO items(name) VALUES ('x')")
                raise ValueError("boom")
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        db.close()


def test_threadlocal_run_inside_transaction_rolls_back(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path))
    try:
        with pytest.raises(ValueError):
            with db.transaction():
                db.run("INSERT INTO items(name) VALUES ('x')")
                raise ValueError("boom")
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        db.close_all()


@pytest.mark.parametrize("kind", ["locked", "threadlocal"])
def test_nested_inner_rollback_keeps_outer(tmp_path, kind):
    db = (ts.LockedConnection(make_db(tmp_path / "locked")) if kind == "locked"
          else ts.ThreadLocalConnection(make_db(tmp_path / "threadlocal")))
    try:
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('outer')")
            with pytest.raises(ValueError):
                with db.transaction() as inner:
                    inner.execute("INSERT INTO items(name) VALUES ('inner')")
                    raise ValueError("inner")
        assert db.query("SELECT name FROM items ORDER BY id") == [("outer",)]
    finally:
        if kind == "locked":
            db.close()
        else:
            db.close_all()


@pytest.mark.parametrize("kind", ["locked", "threadlocal"])
def test_inner_rollback_conflict_keeps_original_error(tmp_path, kind):
    path = make_db(tmp_path / kind)
    db = (ts.LockedConnection(path) if kind == "locked"
          else ts.ThreadLocalConnection(path))
    try:
        db.run("CREATE UNIQUE INDEX items_name_unique ON items(name)")
        db.run("INSERT INTO items(name) VALUES ('dup')")
        with db.transaction() as conn:
            conn.execute("INSERT INTO items(name) VALUES ('outer')")
            with pytest.raises(sqlite3.IntegrityError, match="UNIQUE constraint failed"):
                with db.transaction() as inner:
                    inner.execute("INSERT OR ROLLBACK INTO items(name) VALUES ('dup')")
        assert db.query("SELECT name FROM items ORDER BY id") == [("dup",)]
    finally:
        if kind == "locked":
            db.close()
        else:
            db.close_all()


def test_threadlocal_releases_dead_threads_connections(tmp_path):
    db = ts.ThreadLocalConnection(make_db(tmp_path))

    def worker():
        db.query("SELECT 1")

    threads = [threading.Thread(target=worker) for _ in range(200)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    gc.collect()
    assert db.opened == 200
    assert db.open_count() == 0
    assert db.close_all() == 0


@pytest.mark.parametrize("kind", ["locked", "threadlocal"])
def test_commit_failure_rolls_back(tmp_path, kind):
    path = make_db(tmp_path / kind)
    db = (ts.LockedConnection(path, timeout=0) if kind == "locked"
          else ts.ThreadLocalConnection(path, timeout=0))
    reader = sqlite3.connect(path)
    try:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM items").fetchall()
        seen: dict = {}
        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            with db.transaction() as conn:
                seen["conn"] = conn
                conn.execute("INSERT INTO items(name) VALUES ('x')")
        assert seen["conn"].in_transaction is False
    finally:
        reader.rollback()
        reader.close()
    try:
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        if kind == "locked":
            db.close()
        else:
            db.close_all()


@pytest.mark.parametrize("kind", ["locked", "threadlocal"])
def test_autocommit_true_rejected(tmp_path, kind):
    path = make_db(tmp_path / kind)
    factory = ts.LockedConnection if kind == "locked" else ts.ThreadLocalConnection
    with pytest.raises(ValueError, match="autocommit=True is not supported"):
        factory(path, autocommit=True)
    db = factory(path)
    try:
        assert db.query("SELECT count(*) FROM items") == [(0,)]
    finally:
        if kind == "locked":
            db.close()
        else:
            db.close_all()


def test_autocommit_true_rollback_is_noop(tmp_path):
    # The reason the constructors refuse autocommit=True: rollback() does nothing.
    conn = sqlite3.connect(make_db(tmp_path), autocommit=True)
    try:
        conn.execute("BEGIN")
        conn.execute("INSERT INTO items(name) VALUES ('x')")
        conn.rollback()
        assert conn.in_transaction is True
        assert conn.execute("SELECT count(*) FROM items").fetchone()[0] == 1
    finally:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        conn.close()
