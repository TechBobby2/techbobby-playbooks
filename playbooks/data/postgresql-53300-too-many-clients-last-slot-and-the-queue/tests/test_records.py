"""Every recorded ending, read back through the verdict module rather than asserted twice."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "sandbox"))

import poolverdict as pv  # noqa: E402

RESULTS = HERE / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


WALL = load("02_wall.json")
QUEUE = load("04_queue.json")
TIMEOUTS = load("05_timeouts.json")
IDLE = load("06_idle.json")
CURVE = load("03_poolcurve.json")


def test_wall_every_refusal_is_a_53300_with_backoff():
    for case in WALL["cases"].values():
        for run in case["runs"]:
            for key in ("app_refusal", "res_refusal", "super_refusal"):
                verdict = pv.classify(run[key])
                assert run[key]["sqlstate"] == "53300"
                assert verdict.kind == pv.REFUSED_53300
                assert verdict.retry == "backoff"
            verdict = pv.classify(run["app_at_hard_wall"])
            assert verdict.kind == pv.REFUSED_53300


def test_wall_counts_match_the_configured_slots():
    for case in WALL["cases"].values():
        config = case["config"]
        runs = case["runs"]
        assert all(run["client_backends_at_wall"] == config["max_connections"] for run in runs)
        for run in runs:
            assert run["super_accepted"] == config["superuser_reserved_connections"]
            assert (run["app_accepted"] + run["res_accepted"] + run["super_accepted"]
                    == config["max_connections"])


def test_wall_messages_are_the_three_postgresql_16_lines():
    plain = WALL["cases"]["plain"]["runs"][0]
    reserved = WALL["cases"]["reserved2"]["runs"][0]
    assert plain["app_refusal"]["message"] == (
        "remaining connection slots are reserved for roles with the SUPERUSER attribute")
    assert reserved["app_refusal"]["message"] == (
        'remaining connection slots are reserved for roles with privileges of the '
        '"pg_use_reserved_connections" role')
    assert plain["super_refusal"]["message"] == "sorry, too many clients already"
    assert reserved["reserved_connections"] == 2 and plain["reserved_connections"] == 0


def test_queue_acquire_timeouts_never_reached_the_server():
    block = QUEUE["acquire_timeout"]
    for run in block["runs"]:
        assert run["ok"] + run["timeouts"] == 8
        # Every task that reached a backend committed its row; a timed-out task left none.
        assert run["reached_rows"] == run["ok"]
        assert run["other_failures"] == []
    verdict = pv.classify({"stage": "acquire", "class": block["timeout_classes"][0],
                           "sqlstate": None, "message": block["timeout_messages"][0]})
    assert verdict.kind == pv.POOL_QUEUE_TIMEOUT
    assert verdict.reached_server is False


def test_command_timeout_keeps_the_connection_and_leaves_the_outcome_open():
    block = QUEUE["command_timeout"]
    verdict = pv.classify({"stage": "query", "class": block["error_class"],
                           "sqlstate": block["error_sqlstate"],
                           "message": block["error_message"]})
    assert verdict.kind == pv.COMMAND_TIMEOUT
    assert block["error_class"] == "TimeoutError" and block["error_sqlstate"] is None
    assert block["same_connection"]["ok"] is True
    assert block["same_connection"]["same_pid"] is True
    assert verdict.connection_usable is True and verdict.outcome_known is False


def test_statement_timeout_sqlstate_and_connection_state():
    block = TIMEOUTS["statement_timeout"]
    assert block["error"]["sqlstates"] == ["57014"]
    assert block["error"]["classes"] == ["QueryCanceledError"]
    # The outside-transaction run reused the same connection, so the state is False here.
    verdict = pv.classify({"stage": "query", "class": block["error"]["classes"][0],
                           "sqlstate": "57014", "message": block["error"]["messages"][0],
                           "in_transaction": False})
    assert verdict.kind == pv.STATEMENT_TIMEOUT
    assert block["same_conn_ok"] is True and verdict.connection_usable is True
    assert verdict.outcome_known is True
    inside = pv.classify({"stage": "query", "class": block["error"]["classes"][0],
                          "sqlstate": "57014", "message": block["error"]["messages"][0],
                          "in_transaction": True})
    assert inside.retry == "rollback_first" and inside.connection_usable is False
    assert block["txn_second_sqlstates"] == ["25P02"]
    second = pv.classify({"stage": "query", "class": block["txn_second_classes"][0],
                          "sqlstate": "25P02", "message": block["txn_second_messages"][0]})
    assert second.kind == pv.ABORTED_TRANSACTION and second.retry == "rollback_first"
    assert block["txn_rollback_ok"] is True


def test_lock_timeout_sqlstate():
    block = TIMEOUTS["lock_timeout"]
    assert block["error"]["sqlstates"] == ["55P03"]
    assert block["error"]["classes"] == ["LockNotAvailableError"]
    verdict = pv.classify({"stage": "query", "class": block["error"]["classes"][0],
                           "sqlstate": "55P03", "message": block["error"]["messages"][0],
                           "in_transaction": False})
    assert verdict.kind == pv.LOCK_TIMEOUT
    assert block["same_conn_ok"] is True and block["after_release_ok"] is True
    assert verdict.connection_usable is True


def test_lock_timeout_inside_a_transaction_aborts_the_block():
    block = TIMEOUTS["lock_timeout_in_txn"]
    assert block["error"]["sqlstates"] == ["55P03"]
    assert block["in_transaction"] is True
    assert block["second_sqlstates"] == ["25P02"]
    assert block["second_classes"] == ["InFailedSQLTransactionError"]
    assert block["rollback_ok"] is True and block["after_release_ok"] is True
    verdict = pv.classify({"stage": "query", "class": block["error"]["classes"][0],
                           "sqlstate": "55P03", "message": block["error"]["messages"][0],
                           "in_transaction": True})
    assert verdict.retry == "rollback_first" and verdict.connection_usable is False


def test_the_terminated_client_prints_the_57p01_fatal():
    block = TIMEOUTS["fatal_delivery"]
    assert block["terminated"] is True
    assert block["sqlstates"] == ["57P01"]
    assert block["fatal_lines"] == [
        "FATAL:  57P01: terminating connection due to administrator command"]


def test_terminated_backend_is_a_lost_connection_on_the_client():
    block = TIMEOUTS["terminate_backend"]
    assert block["error_classes"] == ["InterfaceError"]
    assert block["error_sqlstates"] == ["None"]
    assert block["error_messages"] == ["connection is closed"]
    assert block["terminated"] is True
    assert block["pid_still_listed"]["max"] == 0
    # Two lines per direct termination and per pooled one, plus one for each psql statement whose
    # backend was terminated while it slept.
    assert block["server_log_lines"] == TIMEOUTS["runs_each"] * 3
    verdict = pv.classify({"stage": "query", "class": "InterfaceError", "sqlstate": None,
                           "message": "connection is closed"})
    assert verdict.kind == pv.CONNECTION_LOST and verdict.retry == "reconnect"
    assert TIMEOUTS["pool_terminate"]["ok"] is True
    assert TIMEOUTS["pool_terminate"]["replaced"] is True


def test_idle_session_timeout_reaps_and_frees_the_slot():
    block = IDLE["idle_session"]
    assert block["accepted"]["median"] == (
        IDLE["config"]["max_connections"] - IDLE["config"]["superuser_reserved_connections"])
    assert block["reconnect_ok"] is True
    verdict = pv.classify({"stage": "connect", "class": block["refusal_class"],
                           "sqlstate": block["refusal_sqlstate"],
                           "message": block["refusal_message"]})
    assert verdict.kind == pv.REFUSED_53300
    assert block["victim_error_classes"] == ["InterfaceError"]
    assert IDLE["config"]["idle_session_timeout_s"] == 1.0
    assert 0.9 <= block["all_freed_ms"]["median"] / 1000.0 <= 1.1
    assert IDLE["pool_idle"]["ok"] is True and IDLE["pool_idle"]["replaced"] is True


def test_idle_in_transaction_timeout():
    block = IDLE["idle_txn"]
    timeout_ms = IDLE["config"]["idle_in_transaction_session_timeout_s"] * 1000
    assert 0.9 * timeout_ms <= block["gone_ms"]["median"] <= 1.05 * timeout_ms
    assert block["error_classes"] == ["InterfaceError"]
    assert IDLE["config"]["server_log_idle_txn_lines"] == IDLE["runs_each"]


def test_pool_curve_never_exceeds_the_wall():
    allowed = (CURVE["config"]["max_connections"]
               - CURVE["config"]["superuser_reserved_connections"])
    assert CURVE["tasks"] == 24
    for size, cell in CURVE["cells"].items():
        if int(size) <= allowed:
            assert cell["ok"]["median"] == 24
            assert cell["failures"]["median"] == 0
            assert cell["pool_peak"]["median"] == int(size)
        else:
            assert cell["failures"]["median"] > 0
            assert cell["failure_sqlstates"] == ["53300"]
            assert cell["pool_peak"]["median"] == allowed
    four = CURVE["four_pools"]
    assert four["kept"]["median"] + four["failed"]["median"] == 16
    assert four["connections"]["median"] == allowed
    assert four["failure_sqlstates"] == ["53300"]
