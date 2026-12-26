"""Name an asyncpg connection error from its text, and serialise calls on one Connection.

    python3 connbusy.py                       # the measured messages, classified
    python3 connbusy.py --text "connection is closed"
    python3 connbusy.py --json --text "cannot perform operation: another operation is in progress"

The kinds are drawn from asyncpg 0.32.0: the guard text of _Atomic.__enter__ and of
Protocol._check_state (protocol.pyx), the pool proxy wrapper, Connection._check_open,
Pool.release and the server SQLSTATE 25P02 / 08003.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import weakref

RULES = (
    ("another-operation", "another operation is in progress"),
    ("released", "connection has been released back to the pool"),
    ("underlying-closed", "the underlying connection is closed"),
    ("invalid-release", "received invalid connection"),
    ("pool-closing", "pool is closing"),
    ("pool-closed", "pool is closed"),
    ("pool-initializing", "pool is being initialized in another task"),
    ("connection-lost", "connection was closed in the middle of operation"),
    ("aborted-transaction", "current transaction is aborted"),
    ("closed", "connection is closed"),
    ("cursor-state", "cursor cannot be created outside of a transaction"),
)

ACTIONS = {
    "another-operation": (
        "client", True,
        "One Connection runs one statement at a time. Await the call already in flight, or give "
        "each task its own connection from a pool (pool.fetchval / async with pool.acquire()). "
        "If it came from pool.release() or the end of an acquire block, the pool terminated the "
        "connection: call explain with the context argument set to release and acquire a new "
        "connection.",
    ),
    "released": (
        "client", False,
        "The acquire block or pool.release() gave this connection to the pool. Do the work "
        "inside the block, or acquire a connection in the task that needs it.",
    ),
    "underlying-closed": (
        "client", False,
        "The connection was closed or the pool reset failed. Acquire a new connection.",
    ),
    "invalid-release": (
        "client", False,
        "Release the connection to the pool that acquired it, or use async with pool.acquire().",
    ),
    "pool-closing": ("client", False, "The pool is shutting down; a new call will not start."),
    "pool-closed": ("client", False, "The pool was closed; create a new pool."),
    "pool-initializing": ("client", True, "Another task is initialising the pool; await it."),
    "connection-lost": (
        "server", False,
        "The backend or the socket is gone (SQLSTATE 08003). The pool will open a new "
        "connection on the next acquire.",
    ),
    "aborted-transaction": (
        "server", False,
        "The transaction is aborted (SQLSTATE 25P02). ROLLBACK the transaction block; a "
        "SAVEPOINT + ROLLBACK TO SAVEPOINT recovers a single statement.",
    ),
    "closed": ("client", False, "This Connection was closed with close() or terminate()."),
    "cursor-state": (
        "client", False,
        "A cursor needs a transaction: open async with conn.transaction() around the cursor.",
    ),
    "timeout": (
        "client", True,
        "A timeout cancelled the wait: asyncio.wait_for, asyncio.timeout or the timeout= "
        "argument. The connection is usable once the awaiting task has resumed.",
    ),
    "cancelled": (
        "client", True,
        "The task was cancelled. Await the cancelled task (expect asyncio.CancelledError) "
        "before reusing the connection.",
    ),
    "server": ("server", False, "A PostgreSQL error with an SQLSTATE: read the SQLSTATE and message."),
    "other": ("client", False, "Not one of the measured connection-guard messages."),
}

RELEASE_ACTIONS = {
    "another-operation": (
        "client", False,
        "The reset query that pool.release() or an acquire-block exit runs met the guard, and "
        "the pool terminated the connection (the in-flight query gets 08003). Discard the proxy "
        "and acquire a new connection from the pool.",
    ),
}


def classify(text: str) -> str:
    """Return the kind of an asyncpg connection message (text only)."""
    lowered = " ".join(str(text).split()).lower()
    for kind, needle in RULES:
        if needle in lowered:
            return kind
    return "other"


def classify_error(exc: BaseException) -> str:
    """Classify an exception object: the message text, then its type and SQLSTATE."""
    if isinstance(exc, asyncio.CancelledError):
        return "cancelled"
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return "timeout"
    text = getattr(exc, "message", None) or str(exc) or ""
    kind = classify(text)
    if kind != "other":
        return kind
    sqlstate = getattr(exc, "sqlstate", None)
    if sqlstate == "25P02":
        return "aborted-transaction"
    if sqlstate == "08003":
        return "connection-lost"
    if sqlstate:
        return "server"
    return "other"


def explain(exc: BaseException, *, context: str | None = None) -> dict:
    """A dictionary for a log line: kind, where it came from, whether the connection survives.

    The message text cannot tell a statement collision from the same guard met inside
    pool.release(): the reset query is run with execute(query) and no arguments, so it skips
    _Atomic and raises from Protocol._check_state, and the pool then terminates the connection.
    Pass context="release" from the code that wraps pool.release() or an acquire block to get
    retry_same_connection False, the release action and context in the returned dictionary.
    """
    kind = classify_error(exc)
    where, retry_same_connection, action = ACTIONS[kind]
    if context == "release" and kind in RELEASE_ACTIONS:
        where, retry_same_connection, action = RELEASE_ACTIONS[kind]
    return {
        "kind": kind,
        "where": where,
        "retry_same_connection": retry_same_connection,
        "sqlstate": getattr(exc, "sqlstate", None),
        "message": " ".join(str(getattr(exc, "message", None) or exc).split())[:200],
        "action": action,
        "context": context,
    }


LOCKS: "weakref.WeakKeyDictionary[object, asyncio.Lock]" = weakref.WeakKeyDictionary()
_PINNED: "dict[int, list]" = {}


@contextlib.asynccontextmanager
async def one_at_a_time(conn):
    """Hold a per-connection asyncio.Lock around the calls made inside the block.

    Two tasks that enter this block on the same Connection run one after the other instead of
    the second one meeting InterfaceError. A pool.acquire() per task is still preferred when
    the queries do not depend on each other.

    A Connection keys the WeakKeyDictionary, so its lock leaves with it. A PoolConnectionProxy
    has __slots__ = ('_con', '_holder') and no __weakref__, so weakref.ref(proxy) raises
    TypeError: cannot create weak reference to 'PoolConnectionProxy' object. That case keeps
    the lock in _PINNED under id(conn) while a caller is inside or waiting, and drops the
    entry, and the reference to the proxy, when the last caller leaves. The yield sits after
    the except block so an exception raised inside the block reaches the caller unchained.

    The lock is not re-entrant: do not nest one_at_a_time() on the same Connection from one
    task, or the inner block waits forever on the lock the same task holds.
    """
    entry = None
    try:
        lock = LOCKS.get(conn)
        if lock is None:
            lock = asyncio.Lock()
            LOCKS[conn] = lock
    except TypeError:
        entry = _PINNED.get(id(conn))
        if entry is None or entry[0] is not conn:
            entry = [conn, asyncio.Lock(), 0]
            _PINNED[id(conn)] = entry
        entry[2] += 1
        lock = entry[1]
    try:
        async with lock:
            yield conn
    finally:
        if entry is not None:
            entry[2] -= 1
            if entry[2] == 0:
                _PINNED.pop(id(conn), None)


SAMPLES = (
    "cannot perform operation: another operation is in progress",
    "cannot call Connection.fetchval(): connection has been released back to the pool",
    "Pool.release() received invalid connection: <PoolConnectionProxy ...> is not a member "
    "of this pool",
    "connection is closed",
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--text", help="a message to classify")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args()
    texts = [args.text] if args.text else list(SAMPLES)
    rows = []
    for text in texts:
        kind = classify(text)
        where, retry, action = ACTIONS[kind]
        rows.append({"kind": kind, "where": where, "retry_same_connection": retry,
                     "message": text[:120], "action": action})
    if args.json:
        print(json.dumps(rows[0] if args.text else rows, ensure_ascii=False))
    else:
        for row in rows:
            print(f"{row['kind']}: {row['message']}")
        if args.text:
            first = rows[0]
            print(f"where={first['where']} retry_same_connection={first['retry_same_connection']}")
            print(first["action"])


if __name__ == "__main__":
    main()
