"""What one connection error says about where it happened, read as a verdict.

Two endings share the same Python exception class and even the same empty message: a pool
that timed out in its own queue, and a client that cancelled a query after the server had it.
A statement the server aborted on statement_timeout arrives in its own class with SQLSTATE
57014. A log line that keeps only ``type(exc).__name__`` cannot tell the first two apart.

``classify`` reads one observation and separates five things a handler usually merges:

``kind``
    which ending the evidence names;
``reached_server``
    whether the request reached a backend, or was refused at the slot, or never left the pool;
``connection_usable``
    whether the same connection answers a later query with no repair;
``outcome_known``
    whether the server's own reply settles that the statement did not take effect;
``retry``
    what a retry from the same caller would meet: ``backoff``, ``requeue``, ``reuse``,
    ``rollback_first``, ``reconnect``, ``inspect_or_rollback`` or ``none``.

The checks run in the order the server's evidence is stronger than the driver's: SQLSTATE
first, then the stage a bare TimeoutError was raised in, then the FATAL text when the SQLSTATE
did not survive the driver, and last the closed-connection InterfaceError that asyncpg raises
after a backend terminates.

The two server timeouts share one rule inside a transaction block: 57014 and 55P03 both abort
the open transaction, so the connection is not reusable until ``ROLLBACK`` and every later
statement meets 25P02. ``classify`` reads ``in_transaction`` for both, not only for 57014, and
``observation_of`` fills that field from the connection itself when one is handed to it, through
``conn.is_in_transaction()``.

The stage a bare TimeoutError carries separates three endings, not two: raised at ``acquire`` it
never left the pool, raised at ``query`` the server already had the statement, and raised at
``connect`` no session existed at all, so nothing reached a backend and no connection is left to
reuse. That last one is its own kind, ``connect_timeout``, because reading it as a command
timeout would promise a reusable connection that never existed and an unknown outcome for a
statement that was never sent.

A missing field is not evidence either. A ``TimeoutError`` with no stage could be any of the
three, so it becomes ``unknown_timeout`` with no reusable connection and an inspection before a
retry, instead of being read as a command timeout. A server timeout with no transaction state
(``in_transaction`` ``None``, and no connection to ask) could have aborted an open transaction,
so both 57014 and 55P03 take ``rollback_first`` there: a rollback on a connection that was
outside a transaction costs one round trip, and the opposite guess costs a failed retry.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Awaitable, Callable, Mapping

OK = "ok"
REFUSED_53300 = "refused_53300"
POOL_QUEUE_TIMEOUT = "pool_queue_timeout"
CONNECT_TIMEOUT = "connect_timeout"
COMMAND_TIMEOUT = "command_timeout"
UNKNOWN_TIMEOUT = "unknown_timeout"
STATEMENT_TIMEOUT = "statement_timeout"
LOCK_TIMEOUT = "lock_timeout"
ABORTED_TRANSACTION = "aborted_transaction"
CONNECTION_LOST = "connection_lost"
UNKNOWN = "unknown"

KINDS = (OK, REFUSED_53300, POOL_QUEUE_TIMEOUT, CONNECT_TIMEOUT, COMMAND_TIMEOUT,
         UNKNOWN_TIMEOUT, STATEMENT_TIMEOUT, LOCK_TIMEOUT, ABORTED_TRANSACTION,
         CONNECTION_LOST, UNKNOWN)

#: SQLSTATEs this page measured, each with the kind it names.
BY_SQLSTATE = {
    "53300": REFUSED_53300,
    "57014": STATEMENT_TIMEOUT,
    "55P03": LOCK_TIMEOUT,
    "25P02": ABORTED_TRANSACTION,
}

#: The FATAL lines a server writes for 53300 when the driver gave no sqlstate: the hard wall
#: and the two reserved-slot walls of PostgreSQL 16.
REFUSAL_TEXT = ("sorry, too many clients already",
                "remaining connection slots are reserved for roles with")
CLOSED_TEXT = "connection is closed"


@dataclass(frozen=True)
class Verdict:
    """One failed or completed database call, read from what the caller kept."""

    kind: str
    reached_server: bool
    connection_usable: bool
    outcome_known: bool
    retry: str
    reason: str = ""


def classify(observation: Mapping) -> Verdict:
    """Turn an observation into a verdict.

    Recognised keys: ``stage`` (``connect``, ``acquire`` or ``query``), ``class`` (the exception
    class name, empty on success), ``sqlstate``, ``message`` and ``in_transaction``. A key that
    is missing is not a fact: a ``TimeoutError`` with no stage is ``unknown_timeout`` rather than
    a command timeout, and a server timeout with no transaction state takes ``rollback_first``
    rather than ``reuse``.
    """
    exception_class = str(observation.get("class") or "")
    sqlstate = observation.get("sqlstate")
    sqlstate = str(sqlstate) if sqlstate not in (None, "") else None
    message = str(observation.get("message") or "").lower()
    stage = observation.get("stage")
    stage = str(stage) if stage not in (None, "") else None
    state = observation.get("in_transaction")
    in_transaction = bool(state) if state is not None else None

    if not exception_class and sqlstate is None:
        return Verdict(OK, True, True, True, "none", "the call returned")

    # 1. The server's SQLSTATE is the strongest evidence and it survives asyncpg intact.
    if sqlstate in BY_SQLSTATE:
        kind = BY_SQLSTATE[sqlstate]
        if kind == REFUSED_53300:
            return Verdict(kind, True, False, True, "backoff",
                           f"SQLSTATE {sqlstate} at connect")
        if kind in (STATEMENT_TIMEOUT, LOCK_TIMEOUT):
            # 57014 and 55P03 abort an open transaction block; an unreported state is treated
            # as one that might have been open.
            if in_transaction is None:
                return Verdict(kind, True, False, True, "rollback_first",
                               f"SQLSTATE {sqlstate}, transaction state not reported")
            if in_transaction:
                return Verdict(kind, True, False, True, "rollback_first",
                               f"SQLSTATE {sqlstate} inside a transaction")
            return Verdict(kind, True, True, True, "reuse", f"SQLSTATE {sqlstate}")
        return Verdict(ABORTED_TRANSACTION, True, False, True, "rollback_first",
                       f"SQLSTATE {sqlstate}")

    # 2. A bare TimeoutError carries no SQLSTATE: its stage is the only thing that separates a
    #    queue wait from a query the server already had. No stage means no answer.
    if exception_class in ("TimeoutError", "Timeout"):
        if stage == "acquire":
            return Verdict(POOL_QUEUE_TIMEOUT, False, False, True, "requeue",
                           "the pool queue ended the wait")
        if stage == "connect":
            return Verdict(CONNECT_TIMEOUT, False, False, True, "reconnect",
                           "the connect attempt ended before a session existed")
        if stage == "query":
            return Verdict(COMMAND_TIMEOUT, True, True, False, "reuse",
                           "the client cancelled a query the server had received")
        return Verdict(UNKNOWN_TIMEOUT, False, False, False, "inspect_or_rollback",
                       "a TimeoutError with no stage: a queue wait, a connect and a command "
                       "timeout all read this way")

    # 3. A 53300 whose SQLSTATE the caller did not keep: the FATAL text still names the wall.
    if any(phrase in message for phrase in REFUSAL_TEXT):
        return Verdict(REFUSED_53300, True, False, True, "backoff", "FATAL text without sqlstate")

    # 4. asyncpg closes the object when a backend terminates it; the next query sees InterfaceError
    #    with no SQLSTATE at all, and the 57P01 stays in the server log.
    if exception_class == "InterfaceError" and CLOSED_TEXT in message:
        return Verdict(CONNECTION_LOST, False, False, True, "reconnect",
                       "the connection was already closed when the call ran")

    return Verdict(UNKNOWN, stage not in (None, "acquire", "connect"), False, False, "none",
                   f"unclassified {exception_class or 'error'}")


def transaction_state(in_transaction: bool | None, conn: object | None) -> bool | None:
    """The transaction state to record: an explicit answer first, else the connection's own.

    A connection that cannot answer, because it was closed or was never a connection, leaves
    the state as ``None``: an unknown state is not the same claim as a known ``False``.
    """
    if in_transaction is not None:
        return bool(in_transaction)
    ask = getattr(conn, "is_in_transaction", None)
    if conn is None or not callable(ask):
        return None
    try:
        return bool(ask())
    except Exception:  # noqa: BLE001 - a closed connection cannot report its state
        return None


def observation_of(exc: BaseException, stage: str | None = None,
                   in_transaction: bool | None = None,
                   conn: object | None = None) -> dict:
    """The observation ``classify`` reads, built from a caught exception.

    Pass the stage the call was in, and ``conn`` to have the transaction state read from the
    connection (``conn.is_in_transaction()``) instead of from the caller's memory; an explicit
    ``in_transaction`` still wins over it. A stage or a state nobody supplies stays ``None``.
    """
    return {
        "stage": stage,
        "class": type(exc).__name__,
        "sqlstate": getattr(exc, "sqlstate", None),
        "message": str(exc).strip().splitlines()[0] if str(exc).strip() else "",
        "in_transaction": transaction_state(in_transaction, conn),
    }


@dataclass(frozen=True)
class Result:
    ok: bool
    value: object
    verdict: Verdict
    observation: dict


async def guarded(stage: str | None, call: Callable[[], Awaitable],
                  in_transaction: bool | None = None, conn: object | None = None) -> Result:
    """Run one call and return its verdict instead of raising.

    Pass the connection the call ran on as ``conn`` and the transaction state is asked of it
    rather than supplied by the caller.

    Only ``Exception`` is caught: ``asyncio.CancelledError`` and ``KeyboardInterrupt`` derive
    from ``BaseException`` and belong to whoever cancelled the task, not to the database.
    """
    try:
        value = await call()
    except Exception as exc:  # noqa: BLE001 - the classification is the return value
        observation = observation_of(exc, stage, in_transaction, conn)
        return Result(False, None, classify(observation), observation)
    observation = {"stage": stage, "class": "", "sqlstate": None, "message": "",
                   "in_transaction": transaction_state(in_transaction, conn)}
    return Result(True, value, classify(observation), observation)
