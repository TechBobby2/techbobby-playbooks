"""The verdict module: one observation per ending, and the order the evidence is read in."""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "sandbox"))

import poolverdict as pv  # noqa: E402


def test_ok_when_no_exception():
    verdict = pv.classify({"stage": "query", "class": "", "sqlstate": None, "message": ""})
    assert verdict.kind == pv.OK
    assert verdict.reached_server and verdict.connection_usable and verdict.outcome_known
    assert verdict.retry == "none"


def test_refusal_by_sqlstate():
    verdict = pv.classify({"stage": "connect", "class": "TooManyConnectionsError",
                           "sqlstate": "53300", "message": "sorry, too many clients already"})
    assert verdict.kind == pv.REFUSED_53300
    assert verdict.reached_server is True
    assert verdict.connection_usable is False
    assert verdict.outcome_known is True
    assert verdict.retry == "backoff"


def test_refusal_by_text_when_sqlstate_is_lost():
    for message in ("FATAL:  sorry, too many clients already",
                    "remaining connection slots are reserved for roles with the SUPERUSER attribute",
                    'remaining connection slots are reserved for roles with privileges of the '
                    '"pg_use_reserved_connections" role'):
        verdict = pv.classify({"stage": "connect", "class": "OperationalError",
                               "sqlstate": None, "message": message})
        assert verdict.kind == pv.REFUSED_53300
        assert verdict.retry == "backoff"


def test_sqlstate_wins_over_text():
    # Even when a proxy wraps the message, the sqlstate the server sent is the verdict.
    verdict = pv.classify({"stage": "connect", "class": "OperationalError", "sqlstate": "53300",
                           "message": "remaining connection slots are reserved"})
    assert verdict.kind == pv.REFUSED_53300


def test_pool_queue_timeout_never_reached_the_server():
    verdict = pv.classify({"stage": "acquire", "class": "TimeoutError", "sqlstate": None,
                           "message": ""})
    assert verdict.kind == pv.POOL_QUEUE_TIMEOUT
    assert verdict.reached_server is False
    assert verdict.outcome_known is True
    assert verdict.retry == "requeue"


def test_connect_timeout_is_not_a_command_timeout():
    # Regression: a TimeoutError raised at connect has no session behind it, so it must not be
    # read as a command timeout with a reusable connection and an unsettled outcome.
    verdict = pv.classify({"stage": "connect", "class": "TimeoutError", "sqlstate": None,
                           "message": ""})
    assert verdict.kind == pv.CONNECT_TIMEOUT
    assert verdict.reached_server is False
    assert verdict.connection_usable is False
    assert verdict.outcome_known is True
    assert verdict.retry == "reconnect"
    assert verdict.retry != "reuse"


def test_command_timeout_has_an_unknown_outcome():
    verdict = pv.classify({"stage": "query", "class": "TimeoutError", "sqlstate": None,
                           "message": ""})
    assert verdict.kind == pv.COMMAND_TIMEOUT
    assert verdict.reached_server is True
    assert verdict.connection_usable is True
    assert verdict.outcome_known is False
    assert verdict.retry == "reuse"


def test_timeout_without_a_stage_is_not_a_command_timeout():
    # Regression: a TimeoutError with no stage could be a queue wait, a connect or a command
    # timeout, so it must not be read as the one with a reusable connection.
    verdict = pv.classify({"class": "TimeoutError", "sqlstate": None, "message": ""})
    assert verdict.kind == pv.UNKNOWN_TIMEOUT
    assert verdict.reached_server is False
    assert verdict.connection_usable is False
    assert verdict.outcome_known is False
    assert verdict.retry == "inspect_or_rollback"
    assert verdict.retry != "reuse"


def test_an_empty_stage_string_is_treated_as_no_stage():
    verdict = pv.classify({"stage": "", "class": "TimeoutError", "message": ""})
    assert verdict.kind == pv.UNKNOWN_TIMEOUT


def test_observation_of_leaves_a_stage_nobody_gave_out():
    observation = pv.observation_of(TimeoutError())
    assert observation["stage"] is None
    assert pv.classify(observation).kind == pv.UNKNOWN_TIMEOUT


def test_same_class_two_stages_two_kinds():
    acquire = pv.classify({"stage": "acquire", "class": "TimeoutError", "message": ""})
    query = pv.classify({"stage": "query", "class": "TimeoutError", "message": ""})
    assert acquire.kind != query.kind
    assert acquire.reached_server is not query.reached_server


def test_server_timeout_without_a_transaction_state_rolls_back_first():
    # Regression: an unreported state used to read as outside a transaction, which promised a
    # reusable connection for a statement that may have aborted one.
    for class_name, sqlstate in (("QueryCanceledError", "57014"),
                                 ("LockNotAvailableError", "55P03")):
        verdict = pv.classify({"stage": "query", "class": class_name, "sqlstate": sqlstate,
                               "in_transaction": None})
        assert verdict.connection_usable is False
        assert verdict.retry == "rollback_first"
        assert verdict.outcome_known is True
    # And the same answer when the caller kept no key at all.
    bare = pv.classify({"class": "QueryCanceledError", "sqlstate": "57014"})
    assert bare.retry == "rollback_first"


def test_statement_timeout_outside_transaction():
    verdict = pv.classify({"stage": "query", "class": "QueryCanceledError", "sqlstate": "57014",
                           "message": "canceling statement due to statement timeout",
                           "in_transaction": False})
    assert verdict.kind == pv.STATEMENT_TIMEOUT
    assert verdict.connection_usable is True
    assert verdict.outcome_known is True
    assert verdict.retry == "reuse"


def test_statement_timeout_inside_transaction_needs_rollback():
    verdict = pv.classify({"stage": "query", "class": "QueryCanceledError", "sqlstate": "57014",
                           "message": "canceling statement due to statement timeout",
                           "in_transaction": True})
    assert verdict.kind == pv.STATEMENT_TIMEOUT
    assert verdict.connection_usable is False
    assert verdict.retry == "rollback_first"


def test_lock_timeout():
    verdict = pv.classify({"stage": "query", "class": "LockNotAvailableError", "sqlstate": "55P03",
                           "message": "canceling statement due to lock timeout",
                           "in_transaction": False})
    assert verdict.kind == pv.LOCK_TIMEOUT
    assert verdict.connection_usable is True
    assert verdict.retry == "reuse"


def test_lock_timeout_inside_transaction_needs_rollback():
    # Regression: 55P03 aborts a transaction block exactly as 57014 does, so the connection is
    # not reusable and a retry has to roll back first.
    verdict = pv.classify({"stage": "query", "class": "LockNotAvailableError",
                           "sqlstate": "55P03",
                           "message": "canceling statement due to lock timeout",
                           "in_transaction": True})
    assert verdict.kind == pv.LOCK_TIMEOUT
    assert verdict.connection_usable is False
    assert verdict.outcome_known is True
    assert verdict.retry == "rollback_first"


def test_both_server_timeouts_read_in_transaction_alike():
    inside = {"stage": "query", "message": "", "in_transaction": True}
    statement = pv.classify({**inside, "class": "QueryCanceledError", "sqlstate": "57014"})
    lock = pv.classify({**inside, "class": "LockNotAvailableError", "sqlstate": "55P03"})
    assert lock.retry == statement.retry == "rollback_first"
    assert lock.connection_usable is statement.connection_usable is False
    outside = {"stage": "query", "message": "", "in_transaction": False}
    assert pv.classify({**outside, "class": "LockNotAvailableError",
                        "sqlstate": "55P03"}).retry == "reuse"


def test_aborted_transaction():
    verdict = pv.classify({"stage": "query", "class": "InFailedSQLTransactionError",
                           "sqlstate": "25P02",
                           "message": "current transaction is aborted, commands ignored"})
    assert verdict.kind == pv.ABORTED_TRANSACTION
    assert verdict.retry == "rollback_first"


def test_connection_closed_after_terminate():
    verdict = pv.classify({"stage": "query", "class": "InterfaceError", "sqlstate": None,
                           "message": "connection is closed"})
    assert verdict.kind == pv.CONNECTION_LOST
    assert verdict.connection_usable is False
    assert verdict.outcome_known is True
    assert verdict.retry == "reconnect"


def test_unknown_is_not_promoted_to_a_measured_kind():
    verdict = pv.classify({"stage": "query", "class": "ValueError", "sqlstate": None,
                           "message": "something else"})
    assert verdict.kind == pv.UNKNOWN
    assert verdict.retry == "none"


def test_observation_of_keeps_sqlstate_and_first_line():
    class FakeError(Exception):
        sqlstate = "53300"

    exc = FakeError("sorry, too many clients already\nDETAIL: ...")
    observation = pv.observation_of(exc, "connect")
    assert observation == {"stage": "connect", "class": "FakeError", "sqlstate": "53300",
                           "message": "sorry, too many clients already", "in_transaction": None}


def test_observation_reads_transaction_state_from_the_connection():
    class FakeConn:
        def __init__(self, inside):
            self.inside = inside
            self.asked = 0

        def is_in_transaction(self):
            self.asked += 1
            return self.inside

    conn = FakeConn(True)
    observation = pv.observation_of(TimeoutError(), "query", conn=conn)
    assert observation["in_transaction"] is True
    assert conn.asked == 1
    verdict = pv.classify(observation)
    assert verdict.kind == pv.COMMAND_TIMEOUT
    assert verdict.retry == "reuse"


def test_explicit_in_transaction_wins_over_the_connection():
    class FakeConn:
        def is_in_transaction(self):
            return True

    observation = pv.observation_of(TimeoutError(), "query", in_transaction=False,
                                    conn=FakeConn())
    assert observation["in_transaction"] is False


def test_connection_that_cannot_report_leaves_the_state_unknown():
    class ClosedConn:
        def is_in_transaction(self):
            raise RuntimeError("connection is closed")

    assert pv.observation_of(TimeoutError(), "query", conn=ClosedConn())["in_transaction"] is None
    assert pv.observation_of(TimeoutError(), "query", conn=object())["in_transaction"] is None
    # An unknown state is not read as outside a transaction any more: the conservative answer
    # for a server timeout is a rollback first.
    state = pv.classify({"stage": "query", "class": "LockNotAvailableError",
                         "sqlstate": "55P03", "in_transaction": None})
    assert state.retry == "rollback_first"
    assert state.connection_usable is False


def test_a_transaction_taken_from_the_connection_needs_a_rollback():
    class FakeConn:
        def is_in_transaction(self):
            return True

    async def fail():
        exc = RuntimeError("canceling statement due to lock timeout")
        exc.sqlstate = "55P03"
        raise exc

    result = asyncio.run(pv.guarded("query", fail, conn=FakeConn()))
    assert result.verdict.kind == pv.LOCK_TIMEOUT
    assert result.verdict.connection_usable is False
    assert result.verdict.retry == "rollback_first"
    assert result.observation["in_transaction"] is True


def test_guarded_classifies_an_exception():
    async def fail():
        exc = TimeoutError()
        raise exc

    result = asyncio.run(pv.guarded("acquire", fail))
    assert result.ok is False
    assert result.value is None
    assert result.verdict.kind == pv.POOL_QUEUE_TIMEOUT


def test_guarded_returns_value_on_success():
    async def fine():
        return 7

    result = asyncio.run(pv.guarded("query", fine))
    assert result.ok and result.value == 7 and result.verdict.kind == pv.OK


def test_guarded_lets_cancelled_error_through():
    async def cancel_me():
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(pv.guarded("query", cancel_me))


def test_guarded_lets_keyboard_interrupt_through():
    async def interrupt():
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        asyncio.run(pv.guarded("query", interrupt))


def test_every_kind_is_reachable():
    kinds = {pv.classify({"stage": "query", "class": "", "message": ""}).kind}
    samples = [
        {"stage": "connect", "class": "TooManyConnectionsError", "sqlstate": "53300"},
        {"stage": "acquire", "class": "TimeoutError", "message": ""},
        {"stage": "connect", "class": "TimeoutError", "message": ""},
        {"stage": "query", "class": "TimeoutError", "message": ""},
        {"class": "TimeoutError", "message": ""},
        {"stage": "query", "class": "QueryCanceledError", "sqlstate": "57014"},
        {"stage": "query", "class": "LockNotAvailableError", "sqlstate": "55P03"},
        {"stage": "query", "class": "InFailedSQLTransactionError", "sqlstate": "25P02"},
        {"stage": "query", "class": "InterfaceError", "message": "connection is closed"},
        {"stage": "query", "class": "ValueError", "message": "unknown"},
    ]
    for sample in samples:
        kinds.add(pv.classify(sample).kind)
    assert kinds == set(pv.KINDS)
