"""Thread-affinity helpers for Python's sqlite3 module (CPython 3.12, SQLite 3.46)."""
from __future__ import annotations

import re
import sqlite3
import threading
import weakref
from contextlib import contextmanager

THREAD_MESSAGE = "SQLite objects created in a thread can only be used in that same thread."
_ID_PATTERN = re.compile(r"created in thread id (\d+) and this is thread id (\d+)")
_TRANSACTION_MESSAGES = (
    "cannot commit - no transaction is active",
    "cannot rollback - no transaction is active",
    "cannot start a transaction within a transaction",
)
_AUTOCOMMIT_ERROR = (
    "autocommit=True is not supported: rollback() has no effect in that mode, so "
    "transaction() could not undo a failed block; keep the default "
    "autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL")


def is_thread_affinity(exc: BaseException) -> bool:
    """True for the sqlite3.ProgrammingError raised when another thread touches a connection."""
    return (isinstance(exc, sqlite3.ProgrammingError)
            and str(exc).startswith(THREAD_MESSAGE))


def thread_ids(exc: BaseException) -> tuple[int, int] | None:
    """(creating thread id, calling thread id) from the message, or None."""
    match = _ID_PATTERN.search(str(exc))
    if match is None:
        return None
    return int(match.group(1)), int(match.group(2))


def classify(exc: BaseException) -> str:
    """Map an sqlite3 exception to one tag: the failures this module's users hit."""
    message = str(exc)
    if isinstance(exc, sqlite3.ProgrammingError):
        if message.startswith(THREAD_MESSAGE):
            return "thread_affinity"
        if message.startswith("Cannot operate on a closed"):
            return "closed_object"
        if message.startswith("Recursive use of cursors"):
            return "recursive_cursor"
    if isinstance(exc, sqlite3.DatabaseError):
        if message.startswith(_TRANSACTION_MESSAGES):
            return "transaction_state"
        if message.startswith("database is locked"):
            return "database_locked"
    if isinstance(exc, sqlite3.InterfaceError):
        if "bad parameter or other API misuse" in message:
            return "api_misuse"
    return "other"


class _Slot:
    """One thread's connection; collecting the slot closes the connection it owns."""

    __slots__ = ("conn", "generation", "depth", "__weakref__")

    def __init__(self, conn: sqlite3.Connection, generation: int):
        self.conn = conn
        self.generation = generation
        self.depth = 0

    def __del__(self) -> None:
        try:
            self.conn.close()
        except Exception:                                                 # noqa: BLE001
            pass


class ThreadLocalConnection:
    """One sqlite3 connection per thread, opened on first use in that thread.

    Connections are never shared between threads. check_same_thread is set to False
    so that close_all() can run from the shutting-down thread at exit; call close_all()
    only at shutdown or while the pool is idle. The pool keeps only weak references to
    the per-thread slots: when a thread ends its slot is collected and the connection
    closes with it, and open_count() reports the live ones. Nested transaction() blocks
    use SAVEPOINTs, run() inside an open transaction does not commit it, and a failed
    outermost commit() is rolled back before the error is re-raised. autocommit=True
    raises ValueError: rollback() is a no-op in that mode, so a failed transaction()
    block could not be undone.
    """

    def __init__(self, database, **kwargs):
        if kwargs.get("autocommit") is True:
            raise ValueError(_AUTOCOMMIT_ERROR)
        kwargs.setdefault("check_same_thread", False)
        self.database = database
        self.kwargs = kwargs
        self._local = threading.local()
        self._lock = threading.Lock()
        self._all: list[weakref.ref] = []
        self._generation = 0
        self.opened = 0

    def _slot(self) -> _Slot:
        slot = getattr(self._local, "slot", None)
        if slot is None or slot.generation != self._generation:
            conn = sqlite3.connect(self.database, **self.kwargs)
            slot = _Slot(conn, self._generation)
            self._local.slot = slot
            with self._lock:
                self._all = [ref for ref in self._all if ref() is not None]
                self._all.append(weakref.ref(slot))
                self.opened += 1
        return slot

    def connection(self) -> sqlite3.Connection:
        return self._slot().conn

    def open_count(self) -> int:
        """Connections whose owning thread is still alive."""
        with self._lock:
            return sum(1 for ref in self._all if ref() is not None)

    def query(self, sql: str, parameters=()) -> list[tuple]:
        return self.connection().execute(sql, parameters).fetchall()

    def run(self, sql: str, parameters=()) -> int:
        slot = self._slot()
        if slot.depth:
            return slot.conn.execute(sql, parameters).rowcount
        with slot.conn:
            return slot.conn.execute(sql, parameters).rowcount

    @contextmanager
    def transaction(self):
        slot = self._slot()
        conn = slot.conn
        outer = slot.depth == 0
        savepoint = f"ts_savepoint_{slot.depth}"
        if outer:
            if not conn.in_transaction:
                conn.execute("BEGIN")
        else:
            conn.execute(f"SAVEPOINT {savepoint}")
        slot.depth += 1
        try:
            yield conn
        except BaseException:
            slot.depth -= 1
            if outer:
                if conn.in_transaction:
                    conn.rollback()
            elif conn.in_transaction:
                conn.execute(f"ROLLBACK TO {savepoint}")
                conn.execute(f"RELEASE {savepoint}")
            raise
        else:
            slot.depth -= 1
            if outer:
                if conn.in_transaction:
                    try:
                        conn.commit()
                    except BaseException:
                        conn.rollback()
                        raise
            elif conn.in_transaction:
                conn.execute(f"RELEASE {savepoint}")

    def close(self) -> None:
        slot = getattr(self._local, "slot", None)
        if slot is not None:
            slot.conn.close()
            self._local.slot = None

    def close_all(self) -> int:
        """Close every live per-thread connection; the next call reopens.

        Call this only at shutdown or while the pool is idle. Called while another
        thread is inside transaction(), it closes that connection underneath the block:
        SQLite rolls back the open transaction and the rows written in it are lost.
        """
        with self._lock:
            refs, self._all = self._all, []
            self._generation += 1
            slots = [ref() for ref in refs]
        closed = 0
        for slot in slots:
            if slot is None:
                continue
            try:
                slot.conn.close()
                closed += 1
            except sqlite3.Error:
                continue
        return closed


class LockedConnection:
    """One connection shared by threads; every call is serialized by an RLock.

    query() and run() finish their statement before releasing the lock, and
    transaction() holds the lock for the whole block. transaction() nests: the
    outermost block owns commit and rollback, an inner block uses a SAVEPOINT, and
    run() inside an open transaction does not commit it. If the outermost commit()
    raises, the transaction is rolled back before the error propagates.
    autocommit=True raises ValueError: rollback() is a no-op in that mode, so a
    failed transaction() block could not be undone.
    """

    def __init__(self, database, **kwargs):
        if kwargs.get("autocommit") is True:
            raise ValueError(_AUTOCOMMIT_ERROR)
        kwargs.setdefault("check_same_thread", False)
        self._conn = sqlite3.connect(database, **kwargs)
        self._lock = threading.RLock()
        self.owner = threading.get_ident()
        self._depth = 0

    def query(self, sql: str, parameters=()) -> list[tuple]:
        with self._lock:
            return self._conn.execute(sql, parameters).fetchall()

    def run(self, sql: str, parameters=()) -> int:
        with self._lock:
            if self._depth:
                return self._conn.execute(sql, parameters).rowcount
            with self._conn:
                return self._conn.execute(sql, parameters).rowcount

    @contextmanager
    def transaction(self):
        with self._lock:
            conn = self._conn
            outer = self._depth == 0
            savepoint = f"ts_savepoint_{self._depth}"
            if outer:
                if not conn.in_transaction:
                    conn.execute("BEGIN")
            else:
                conn.execute(f"SAVEPOINT {savepoint}")
            self._depth += 1
            try:
                yield conn
            except BaseException:
                self._depth -= 1
                if outer:
                    if conn.in_transaction:
                        conn.rollback()
                elif conn.in_transaction:
                    conn.execute(f"ROLLBACK TO {savepoint}")
                    conn.execute(f"RELEASE {savepoint}")
                raise
            else:
                self._depth -= 1
                if outer:
                    if conn.in_transaction:
                        try:
                            conn.commit()
                        except BaseException:
                            conn.rollback()
                            raise
                elif conn.in_transaction:
                    conn.execute(f"RELEASE {savepoint}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def connect(database: str, mode: str = "threadlocal", **kwargs):
    """Return a ThreadLocalConnection ('threadlocal') or LockedConnection ('locked')."""
    if mode == "threadlocal":
        return ThreadLocalConnection(database, **kwargs)
    if mode == "locked":
        return LockedConnection(database, **kwargs)
    raise ValueError(f"unknown mode {mode!r}")
