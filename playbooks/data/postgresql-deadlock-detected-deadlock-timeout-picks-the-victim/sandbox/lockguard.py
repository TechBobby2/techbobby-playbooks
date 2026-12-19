"""Classify PostgreSQL lock failures and rerun the transaction that died.

Only two SQLSTATEs mean "the server aborted this transaction so the other one could
finish": 40P01 deadlock_detected and 40001 serialization_failure. Both are safe to retry
by running the whole unit of work again, because the server rolled the transaction back.
A lock timeout (55P03) or a statement timeout (57014) only cancels the statement and
leaves the transaction open, so this module never retries those unless asked to.
"""
from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field

WAITERS_SQL = """
SELECT pid, wait_event_type, wait_event, pg_blocking_pids(pid) AS blockers
FROM pg_stat_activity
WHERE cardinality(pg_blocking_pids(pid)) > 0
ORDER BY pid
""".strip()

DEADLOCK = "40P01"
SERIALIZATION = "40001"
LOCK_TIMEOUT = "55P03"
STATEMENT_TIMEOUT = "57014"
IN_FAILED_TRANSACTION = "25P02"

# The two SQLSTATEs after which PostgreSQL has already rolled the transaction back.
RETRY_SQLSTATES = frozenset({DEADLOCK, SERIALIZATION})
# Timeouts cancel one statement and leave the transaction aborted (25P02) until ROLLBACK.
TIMEOUT_SQLSTATES = frozenset({LOCK_TIMEOUT, STATEMENT_TIMEOUT})

_KINDS = {
    DEADLOCK: ("deadlock", "the server aborted this transaction to break a lock cycle; run it again"),
    SERIALIZATION: ("serialization_failure", "the snapshot this transaction read was superseded; run it again"),
    LOCK_TIMEOUT: ("lock_timeout", "lock_timeout or NOWAIT cancelled the statement; the transaction is still open"),
    STATEMENT_TIMEOUT: ("statement_timeout", "statement_timeout cancelled the statement; the transaction is still open"),
    IN_FAILED_TRANSACTION: ("aborted_transaction", "a command arrived after an earlier error aborted the transaction; ROLLBACK first"),
}


@dataclass(frozen=True)
class Verdict:
    sqlstate: str | None
    kind: str
    retry: bool
    reason: str


@dataclass
class RetryReport:
    attempts: int = 0
    sqlstates: list[str] = field(default_factory=list)
    delays: list[float] = field(default_factory=list)
    last: Verdict | None = None

    def as_dict(self) -> dict:
        return {"attempts": self.attempts, "sqlstates": list(self.sqlstates),
                "delays": [round(d, 4) for d in self.delays],
                "last": (None if self.last is None else
                         {"sqlstate": self.last.sqlstate, "kind": self.last.kind,
                          "retry": self.last.retry, "reason": self.last.reason})}


def sqlstate_of(exc: BaseException) -> str | None:
    """The SQLSTATE of ``exc`` or of the first exception in its chain that carries one."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        state = getattr(current, "sqlstate", None)
        if isinstance(state, str) and len(state) == 5 and state.isalnum():
            return state.upper()
        current = current.__cause__ if current.__cause__ is not None else current.__context__
    return None


def classify(exc: BaseException, *, retry_timeouts: bool = False) -> Verdict:
    """Name the failure behind ``exc`` and say whether the transaction should run again."""
    state = sqlstate_of(exc)
    if state is None:
        return Verdict(None, "other", False, "no SQLSTATE on the exception or its chain")
    kind, reason = _KINDS.get(state, ("other", "not a lock failure this module retries"))
    retry = state in RETRY_SQLSTATES or (retry_timeouts and state in TIMEOUT_SQLSTATES)
    return Verdict(state, kind, retry, reason)


def backoff_delay(attempt: int, *, base: float = 0.05, factor: float = 3.0,
                  cap: float = 1.0, jitter: float = 0.2,
                  rng: random.Random | None = None) -> float:
    """Seconds to wait before attempt ``attempt + 1``: base, base*factor, ... capped, +/- jitter.

    ``attempt`` is 1-based: the delay after the first failure is ``base``.
    """
    if attempt < 1:
        raise ValueError("attempt is 1-based")
    if jitter < 0 or jitter > 1:
        raise ValueError("jitter is a fraction between 0 and 1")
    try:
        raw = min(cap, base * (factor ** (attempt - 1)))
    except OverflowError:                                # a large attempt is simply past the cap
        raw = cap
    if jitter == 0:
        return raw
    draw = (rng or random).uniform(-jitter, jitter)
    return max(0.0, raw * (1.0 + draw))


async def _rollback(conn) -> None:
    try:
        await conn.execute("ROLLBACK")
    except Exception:                                    # noqa: BLE001 - nothing left to undo
        pass


async def retry_transaction(conn, body, *, max_attempts: int = 4, base_delay: float = 0.05,
                            factor: float = 3.0, cap: float = 1.0, jitter: float = 0.2,
                            retry_timeouts: bool = False, sleep=asyncio.sleep,
                            rng: random.Random | None = None):
    """Run ``body(conn)`` inside BEGIN ... COMMIT, rerunning the whole transaction on 40P01/40001.

    ``body`` must not issue BEGIN, COMMIT or ROLLBACK itself, and ``conn`` must not already
    be in a transaction. Returns ``(result, report)``; re-raises the last exception when it
    is not retryable or when attempts run out. ``asyncio.CancelledError`` and other
    BaseExceptions are not retried, but the transaction is rolled back before they leave the
    function so the connection is not handed back in an aborted state.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least 1")
    in_transaction = getattr(conn, "is_in_transaction", None)
    if callable(in_transaction) and in_transaction():
        raise RuntimeError("connection is already in a transaction; commit or roll it back first")
    report = RetryReport()
    for attempt in range(1, max_attempts + 1):
        report.attempts = attempt
        try:
            await conn.execute("BEGIN")
            result = await body(conn)
            await conn.execute("COMMIT")
            return result, report
        except Exception as exc:                         # noqa: BLE001 - classified below
            verdict = classify(exc, retry_timeouts=retry_timeouts)
            report.last = verdict
            await _rollback(conn)
            if verdict.sqlstate is not None:
                report.sqlstates.append(verdict.sqlstate)
            if not verdict.retry or attempt == max_attempts:
                raise
            delay = backoff_delay(attempt, base=base_delay, factor=factor, cap=cap,
                                  jitter=jitter, rng=rng)
            report.delays.append(delay)
            await sleep(delay)
        except BaseException:                            # cancellation, shutdown: no retry
            await _rollback(conn)
            raise
    raise RuntimeError("unreachable")                   # pragma: no cover
