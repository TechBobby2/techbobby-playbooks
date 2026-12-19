"""Unit tests for lockguard: classification, backoff, and the retry loop with a scripted connection."""
from __future__ import annotations

import asyncio
import random

import pytest

import lockguard


class PgError(Exception):
    def __init__(self, sqlstate, message="server said no", detail=None):
        super().__init__(message)
        self.sqlstate = sqlstate
        self.message = message
        self.detail = detail


class FakeConn:
    """Records every statement it is sent; ROLLBACK can be made to fail."""

    def __init__(self, fail_rollback: bool = False, in_transaction: bool = False):
        self.calls: list[str] = []
        self.fail_rollback = fail_rollback
        self.in_transaction = in_transaction

    def is_in_transaction(self) -> bool:
        return self.in_transaction

    async def execute(self, sql: str):
        self.calls.append(sql)
        if sql == "ROLLBACK" and self.fail_rollback:
            raise PgError(None, "connection is closed")
        return "OK"


def run(coro):
    return asyncio.run(coro)


# ------------------------------------------------------------------ classify

def test_deadlock_is_retried():
    verdict = lockguard.classify(PgError("40P01", "deadlock detected"))
    assert (verdict.sqlstate, verdict.kind, verdict.retry) == ("40P01", "deadlock", True)


def test_serialization_failure_is_retried():
    verdict = lockguard.classify(PgError("40001", "could not serialize access due to concurrent update"))
    assert verdict.kind == "serialization_failure" and verdict.retry is True


@pytest.mark.parametrize("sqlstate,kind", [
    ("55P03", "lock_timeout"), ("57014", "statement_timeout"), ("25P02", "aborted_transaction"),
])
def test_timeouts_and_aborted_transactions_are_not_retried_by_default(sqlstate, kind):
    verdict = lockguard.classify(PgError(sqlstate))
    assert verdict.kind == kind and verdict.retry is False


def test_retry_timeouts_flag_only_turns_on_the_two_timeout_states():
    assert lockguard.classify(PgError("55P03"), retry_timeouts=True).retry is True
    assert lockguard.classify(PgError("57014"), retry_timeouts=True).retry is True
    assert lockguard.classify(PgError("25P02"), retry_timeouts=True).retry is False
    assert lockguard.classify(PgError("40P01"), retry_timeouts=True).retry is True


def test_other_and_missing_sqlstates_are_never_retried():
    other = lockguard.classify(PgError("23505", "duplicate key value violates unique constraint"))
    assert other.sqlstate == "23505" and other.kind == "other" and other.retry is False
    plain = lockguard.classify(ValueError("not a database error"))
    assert plain.sqlstate is None and plain.kind == "other" and plain.retry is False


def test_lowercase_sqlstate_is_normalised():
    assert lockguard.classify(PgError("40p01")).sqlstate == "40P01"


def test_a_malformed_sqlstate_is_ignored():
    assert lockguard.classify(PgError(40001)).sqlstate is None
    assert lockguard.classify(PgError("40P0")).sqlstate is None
    assert lockguard.classify(PgError("40P01x")).sqlstate is None
    assert lockguard.classify(PgError(None)).sqlstate is None


def test_a_wrapped_deadlock_is_found_through_the_cause_chain():
    try:
        try:
            raise PgError("40P01", "deadlock detected")
        except PgError as inner:
            raise RuntimeError("retryable unit failed") from inner
    except RuntimeError as outer:
        verdict = lockguard.classify(outer)
    assert verdict.sqlstate == "40P01" and verdict.kind == "deadlock" and verdict.retry is True


def test_the_implicit_context_chain_is_followed_too():
    error = RuntimeError("wrapper")
    error.__context__ = PgError("40001")
    assert lockguard.classify(error).sqlstate == "40001"


def test_a_cyclic_cause_chain_terminates():
    first = RuntimeError("a")
    second = RuntimeError("b")
    first.__cause__ = second
    second.__cause__ = first
    verdict = lockguard.classify(first)
    assert verdict.sqlstate is None and verdict.retry is False


def test_sqlstate_of_returns_the_first_state_in_the_chain():
    error = RuntimeError("outer")
    error.__cause__ = PgError("40001", "x")
    assert lockguard.sqlstate_of(error) == "40001"


# ------------------------------------------------------------------ backoff

def test_backoff_grows_by_the_factor_and_caps():
    delays = [lockguard.backoff_delay(n, jitter=0) for n in (1, 2, 3, 4, 5)]
    assert delays == pytest.approx([0.05, 0.15, 0.45, 1.0, 1.0])


def test_backoff_respects_a_lower_cap():
    assert [lockguard.backoff_delay(n, jitter=0, cap=0.2)
            for n in (1, 2, 3)] == pytest.approx([0.05, 0.15, 0.2])


def test_backoff_jitter_stays_inside_the_band_and_is_seedable():
    a = lockguard.backoff_delay(3, jitter=0.2, rng=random.Random(7))
    b = lockguard.backoff_delay(3, jitter=0.2, rng=random.Random(7))
    assert a == b
    assert 0.45 * 0.8 <= a <= 0.45 * 1.2


def test_backoff_rejects_bad_arguments():
    with pytest.raises(ValueError):
        lockguard.backoff_delay(0)
    with pytest.raises(ValueError):
        lockguard.backoff_delay(1, jitter=1.5)


def test_a_huge_attempt_stays_at_the_cap_instead_of_overflowing():
    assert lockguard.backoff_delay(2000, jitter=0) == 1.0
    assert lockguard.backoff_delay(2000, jitter=0, cap=0.3) == 0.3


# ------------------------------------------------------------------ retry loop

def test_a_deadlock_is_retried_and_the_transaction_rerun_from_begin():
    conn = FakeConn()
    seen = {"n": 0}

    async def body(_conn):
        seen["n"] += 1
        if seen["n"] == 1:
            raise PgError("40P01", "deadlock detected")
        return "committed"

    delays: list[float] = []

    async def sleep(delay):
        delays.append(delay)

    result, report = run(lockguard.retry_transaction(conn, body, max_attempts=4, jitter=0,
                                                     sleep=sleep))
    assert result == "committed"
    assert report.attempts == 2
    assert report.sqlstates == ["40P01"]
    assert report.delays == [0.05] and delays == [0.05]
    assert conn.calls == ["BEGIN", "ROLLBACK", "BEGIN", "COMMIT"]
    assert report.last.kind == "deadlock" and report.last.retry is True


def test_attempts_run_out_and_the_last_error_is_raised():
    conn = FakeConn()

    async def body(_conn):
        raise PgError("40001", "could not serialize access due to concurrent update")

    async def sleep(_delay):
        return None

    with pytest.raises(PgError) as caught:
        run(lockguard.retry_transaction(conn, body, max_attempts=3, jitter=0, sleep=sleep))
    assert caught.value.sqlstate == "40001"
    assert conn.calls == ["BEGIN", "ROLLBACK"] * 3


def test_the_report_records_every_attempt_and_delay():
    conn = FakeConn()
    states = iter(["40P01", "40001", "40P01"])

    async def body(_conn):
        state = next(states, None)
        if state:
            raise PgError(state, "retry me")
        return 42

    async def sleep(_delay):
        return None

    result, report = run(lockguard.retry_transaction(conn, body, max_attempts=4, jitter=0,
                                                     sleep=sleep))
    assert result == 42 and report.attempts == 4
    assert report.sqlstates == ["40P01", "40001", "40P01"]
    assert report.delays == pytest.approx([0.05, 0.15, 0.45])
    as_dict = report.as_dict()
    assert as_dict["attempts"] == 4 and as_dict["last"]["sqlstate"] == "40P01"


def test_a_lock_timeout_is_raised_without_a_second_attempt():
    conn = FakeConn()

    async def body(_conn):
        raise PgError("55P03", "canceling statement due to lock timeout")

    async def sleep(_delay):
        raise AssertionError("sleep must not be called for a non-retryable error")

    with pytest.raises(PgError):
        run(lockguard.retry_transaction(conn, body, sleep=sleep))
    assert conn.calls == ["BEGIN", "ROLLBACK"]


def test_a_plain_exception_is_rolled_back_and_not_retried():
    conn = FakeConn()

    async def body(_conn):
        raise ValueError("bug in the unit of work")

    with pytest.raises(ValueError):
        run(lockguard.retry_transaction(conn, body, jitter=0, sleep=lambda d: asyncio.sleep(0)))
    assert conn.calls == ["BEGIN", "ROLLBACK"]


def test_cancellation_is_not_retried_but_rolls_the_transaction_back():
    conn = FakeConn()

    async def body(_conn):
        raise asyncio.CancelledError()

    async def sleep(_delay):
        raise AssertionError("cancelled work must not sleep and retry")

    with pytest.raises(asyncio.CancelledError):
        run(lockguard.retry_transaction(conn, body, sleep=sleep))
    assert conn.calls == ["BEGIN", "ROLLBACK"]


def test_a_shutdown_signal_also_rolls_back_before_it_propagates():
    conn = FakeConn(fail_rollback=True)

    async def body(_conn):
        raise SystemExit(3)

    with pytest.raises(SystemExit):
        run(lockguard.retry_transaction(conn, body))
    assert conn.calls == ["BEGIN", "ROLLBACK"]


def test_a_connection_already_in_a_transaction_is_refused_before_begin():
    conn = FakeConn(in_transaction=True)

    async def body(_conn):
        raise AssertionError("body must not run on an open transaction")

    with pytest.raises(RuntimeError, match="already in a transaction"):
        run(lockguard.retry_transaction(conn, body))
    assert conn.calls == []


def test_max_attempts_must_be_positive():
    conn = FakeConn()

    async def body(_conn):
        return 1

    with pytest.raises(ValueError):
        run(lockguard.retry_transaction(conn, body, max_attempts=0))
    assert conn.calls == []


def test_a_failed_rollback_does_not_mask_the_retry():
    conn = FakeConn(fail_rollback=True)
    seen = {"n": 0}

    async def body(_conn):
        seen["n"] += 1
        if seen["n"] == 1:
            raise PgError("40P01")
        return "ok"

    async def sleep(_delay):
        return None

    result, report = run(lockguard.retry_transaction(conn, body, jitter=0, sleep=sleep))
    assert result == "ok" and report.attempts == 2
    assert conn.calls == ["BEGIN", "ROLLBACK", "BEGIN", "COMMIT"]


def test_retry_timeouts_opt_in_reruns_a_lock_timeout():
    conn = FakeConn()
    seen = {"n": 0}

    async def body(_conn):
        seen["n"] += 1
        if seen["n"] == 1:
            raise PgError("55P03", "canceling statement due to lock timeout")
        return "ok"

    async def sleep(_delay):
        return None

    result, report = run(lockguard.retry_transaction(conn, body, retry_timeouts=True, jitter=0,
                                                     sleep=sleep))
    assert result == "ok" and report.attempts == 2 and report.sqlstates == ["55P03"]
