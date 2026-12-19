"""The recorded JSON files: every probe's numbers read back and checked against each other."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RESULTS = HERE / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


HOST = load("01_host.json")
DEADLOCK = load("02_deadlock.json")
LOGS = load("03_logs.json")
SOURCES = load("04_sources.json")
EXTRA = load("05_extra.json")
SAVEPOINT_LOCKS = load("06_savepoint_locks.json")
CELLS = DEADLOCK["cells"]
EXTRA_CELLS = EXTRA["cells"]
SP_LOCKS = SAVEPOINT_LOCKS["cells"]["savepoint_locks"]
RUNS = DEADLOCK["runs_each"]


def summary(name: str) -> dict:
    return CELLS[name]["summary"]


def runs(name: str) -> list[dict]:
    return CELLS[name]["runs"]


# ------------------------------------------------------------------ host

def test_host_records_the_server_and_the_lock_defaults():
    assert HOST["server_version"] == "16.2" and HOST["server_version_num"] == 160002
    assert HOST["server_package"]["name"] == "pgserver" and HOST["server_package"]["bundled"]
    assert HOST["server_package"]["version"] == "0.1.4"
    assert HOST["defaults"]["deadlock_timeout_ms"] == 1000
    assert HOST["defaults"]["deadlock_timeout"] == "1s"
    assert HOST["defaults"]["log_lock_waits"] == "off"
    assert HOST["defaults"]["log_min_messages"] == "warning"
    assert HOST["defaults"]["lock_timeout"] == "0"
    assert HOST["defaults"]["statement_timeout"] == "0"
    assert HOST["defaults"]["max_locks_per_transaction"] == 64


# ------------------------------------------------------------------ matrix shape

def test_every_cell_has_five_runs():
    assert RUNS == 5 and len(CELLS) == 19
    for name, cell in CELLS.items():
        assert len(cell["runs"]) == RUNS, name
        assert [run["run"] for run in cell["runs"]] == [1, 2, 3, 4, 5], name


DEADLOCK_CELLS = ("opposite_update", "for_update", "advisory_xact", "three_ring", "simultaneous",
                  "timeout_50ms", "timeout_200ms", "timeout_1000ms", "short_timeout_flip")


def test_every_deadlock_cell_ends_in_40p01_deadlock_detected():
    for name in DEADLOCK_CELLS:
        assert summary(name)["sqlstates"] == ["40P01"], name
        assert summary(name)["messages"] == ["deadlock detected"], name
        assert summary(name)["classes"] == ["DeadlockDetectedError"], name
        for run in runs(name):
            victim = run["victim"]
            assert victim in ("a", "b"), (name, run["run"])
            assert run[victim]["ok"] is False and run[victim]["sqlstate"] == "40P01"
            survivor = "b" if victim == "a" else "a"
            assert run[survivor]["ok"] is True, (name, run["run"])


def test_only_one_transaction_is_aborted_in_each_deadlock_run():
    for name in DEADLOCK_CELLS:
        for run in runs(name):
            errors = [side for side in ("a", "b", "c") if side in run and run[side].get("ok") is False]
            assert len(errors) == 1, (name, run["run"], errors)


# ------------------------------------------------------------------ victim and timing

def test_opposite_update_aborts_the_transaction_that_started_waiting_first():
    summary_ = summary("opposite_update")
    assert summary_["victims"]["a"] == 5 and summary_["victims"]["b"] == 0
    latency = summary_["latency_ms"]
    assert 1000 <= latency["median"] <= 1020 and latency["min"] >= 995
    assert summary_["detail_lines"] == [2]
    cycle = summary_["cycle_ms"]
    assert 895 <= cycle["median"] <= 905          # t1 is 100 ms after t0


def test_simultaneous_waits_can_abort_either_side():
    victims = summary("simultaneous")["victims"]
    assert victims["a"] + victims["b"] == 5
    assert victims["a"] >= 1 and victims["b"] >= 1


def test_three_ring_aborts_one_process_and_prints_three_lines():
    summary_ = summary("three_ring")
    assert summary_["victims"]["a"] == 5
    assert summary_["detail_lines"] == [3]
    assert 1000 <= summary_["latency_ms"]["median"] <= 1020
    for run in runs("three_ring"):
        assert run["victim"] == "a" and run["a"]["sqlstate"] == "40P01"
        assert len(run["a"]["detail"].splitlines()) == 3
        assert run["b"]["ok"] and run["c"]["ok"]


def test_for_update_and_advisory_locks_deadlock_the_same_way():
    for name in ("for_update", "advisory_xact"):
        summary_ = summary(name)
        assert summary_["victims"]["a"] == 5 and summary_["detail_lines"] == [2]
        assert 1000 <= summary_["latency_ms"]["median"] <= 1020


def test_the_advisory_detail_names_an_advisory_lock_and_for_update_names_the_tuple():
    advisory = runs("advisory_xact")[0]["a"]["detail"]
    assert "advisory lock" in advisory and "ExclusiveLock" in advisory
    for_update = runs("for_update")[0]["a"]["detail"]
    assert "ShareLock on transaction" in for_update
    assert runs("for_update")[0]["a"]["context"] == "while locking tuple (0,2) in relation \"accounts\""
    assert runs("for_update")[0]["a"]["detail"].count("waits for ShareLock") == 2


def test_detection_latency_tracks_deadlock_timeout():
    medians = {name: summary(name)["latency_ms"]["median"]
               for name in ("timeout_50ms", "timeout_200ms", "timeout_1000ms")}
    assert 45 <= medians["timeout_50ms"] <= 60
    assert 195 <= medians["timeout_200ms"] <= 215
    assert 995 <= medians["timeout_1000ms"] <= 1020
    assert medians["timeout_50ms"] < medians["timeout_200ms"] < medians["timeout_1000ms"]
    for name, target in (("timeout_50ms", 50), ("timeout_200ms", 200), ("timeout_1000ms", 1000)):
        for run in runs(name):
            assert run["deadlock_timeout"] in (f"{target}ms", "1s" if target == 1000 else None)


def test_when_the_first_timer_fires_before_the_cycle_exists_the_later_waiter_is_aborted():
    summary_ = summary("short_timeout_flip")
    assert summary_["victims"]["b"] == 5 and summary_["victims"]["a"] == 0
    latency = summary_["latency_ms"]
    assert 145 <= latency["median"] <= 165            # 100 ms gap + 50 ms timer
    assert 45 <= summary_["cycle_ms"]["median"] <= 60


def test_after_40p01_the_victim_transaction_is_aborted_25p02():
    summary_ = summary("opposite_update")
    assert summary_["after_error_sqlstates"] == ["25P02"]
    assert summary_["after_error_messages"] == [
        "current transaction is aborted, commands ignored until end of transaction block"]


def test_the_snapshot_shows_a_sharelock_wait_on_a_transaction_id():
    assert summary("opposite_update")["wait_events"] == [["Lock", "transactionid"]]
    assert summary("opposite_update")["waiting_locktypes"] == [["transactionid", "ShareLock"]]
    for run in runs("opposite_update"):
        activity = run["snapshot"]["activity"]
        assert all(a["blocker_count"] == 1 for a in activity)
        for waiter in run["snapshot"]["waiting_locks"]:
            assert waiter["locktype"] == "transactionid" and waiter["mode"] == "ShareLock"
            assert waiter["xid"] is not None


# ------------------------------------------------------------------ controls and lookalikes

def test_ordered_control_waits_and_then_commits_without_an_error():
    summary_ = summary("ordered_control")
    assert summary_["all_ok"] is True
    assert 400 <= summary_["waited_ms"]["median"] <= 410
    assert summary_["balances"] == [[80, 120, 100]]


def test_a_wait_longer_than_deadlock_timeout_without_a_cycle_completes():
    summary_ = summary("no_cycle_control")
    assert summary_["all_ok"] is True
    assert 1500 <= summary_["waited_ms"]["median"] <= 1510
    assert summary_["hold_ms"] == 1500
    assert summary_["balances"] == [[80, 110, 100]]


def test_lock_timeout_55p03_fires_before_the_detector():
    summary_ = summary("lock_timeout")
    assert summary_["sqlstates"] == ["55P03"] and summary_["classes"] == ["LockNotAvailableError"]
    assert summary_["messages"] == ["canceling statement due to lock timeout"]
    assert 195 <= summary_["at_ms"]["median"] <= 210
    assert summary_["after_error_sqlstates"] == ["25P02"]
    assert summary_["a_all_ok"] is True
    assert summary_["balances"] == [[100, 100, 100]]
    assert 95 <= summary_["unblocked_ms"]["median"] <= 110      # released only by the ROLLBACK


def test_nowait_55p03_is_a_different_message_than_lock_timeout():
    summary_ = summary("nowait")
    assert summary_["sqlstates"] == ["55P03"]
    assert summary_["messages"] == ['could not obtain lock on row in relation "accounts"']
    assert summary_["at_ms"]["median"] < 5
    assert summary_["after_error_sqlstates"] == ["25P02"]


def test_skip_locked_returns_the_rows_that_were_not_locked():
    summary_ = summary("skip_locked")
    assert summary_["ids"] == [[2, 3]]
    assert summary_["at_ms"]["median"] < 5


def test_statement_timeout_is_57014_at_its_deadline():
    summary_ = summary("statement_timeout")
    assert summary_["sqlstates"] == ["57014"] and summary_["classes"] == ["QueryCanceledError"]
    assert summary_["messages"] == ["canceling statement due to statement timeout"]
    assert 295 <= summary_["at_ms"]["median"] <= 310
    assert summary_["after_error_sqlstates"] == ["25P02"]


def test_repeatable_read_raises_40001_while_read_committed_waits_and_succeeds():
    rr = summary("serialization_rr")
    assert rr["ok_runs"] == 0 and rr["sqlstates"] == ["40001"]
    assert rr["messages"] == ["could not serialize access due to concurrent update"]
    assert rr["classes"] == ["SerializationError"]
    assert 295 <= rr["at_ms"]["median"] <= 310
    assert rr["snapshot_balance"] == [100]
    rc = summary("read_committed_control")
    assert rc["ok_runs"] == 5 and rc["sqlstates"] == []
    assert 295 <= rc["at_ms"]["median"] <= 310
    assert rc["balances"] == [[95, 100, 100]]


def test_savepoint_error_aborts_the_transaction_and_the_outer_lock_still_blocks():
    summary_ = summary("savepoint_recovery")
    assert summary_["victims"] == ["a"] and summary_["sqlstates"] == ["40P01"]
    assert summary_["select_after_error_ok"] == [False] * 5
    assert summary_["b_still_blocked"] == [True] * 5
    assert summary_["b_after"] == [True] * 5
    assert summary_["balances"] == [[90, 110, 100]]
    assert 1100 <= summary_["b_unblocked_ms"]["median"] <= 1115


def test_retry_pair_always_takes_three_attempts_in_total():
    summary_ = summary("retry_pair")
    for run in runs("retry_pair"):
        assert run["a"]["attempts"] + run["b"]["attempts"] == 3
        assert run["a"]["result"] == "a committed" and run["b"]["result"] == "b committed"
        assert run["a"]["sqlstates"] + run["b"]["sqlstates"] == ["40P01"]
        assert run["a"]["delays"] + run["b"]["delays"] == [0.05]
    assert summary_["balances"] == [[80, 120, 100]]
    assert 1240 <= summary_["wall_ms"]["median"] <= 1270


# ------------------------------------------------------------------ logs

def test_default_log_holds_the_error_block_and_no_lock_wait_lines():
    summary_ = LOGS["summary"]
    assert summary_["default_still_or_detected"] == [0]
    assert summary_["default_messages"] == ["deadlock detected"]
    assert summary_["default_hints"] == ["See server log for query details."]
    assert summary_["default_detail_line_counts"] == [4]
    assert summary_["contexts"] == ['while updating tuple (0,2) in relation "accounts"']
    assert summary_["statements"] == ["UPDATE accounts SET balance = balance + 10 WHERE id = 2"]
    raw = LOGS["default"]["runs"][0]["raw_error_block"]
    assert raw[0] == "ERROR:  deadlock detected"
    assert raw[-1].startswith("STATEMENT:")


def test_log_lock_waits_emits_still_waiting_at_deadlock_timeout():
    summary_ = LOGS["summary"]
    assert summary_["lock_waits_on_still_lines"] == [True]
    assert summary_["lock_waits_on_detected_lines"] == [True]
    assert 995 <= summary_["lock_waits_on_still_after_ms"]["median"] <= 1010
    assert 1295 <= summary_["lock_waits_on_acquired_after_ms"]["median"] <= 1310
    assert 1295 <= summary_["lock_waits_on_waited_ms"]["median"] <= 1310
    assert 995 <= summary_["lock_waits_on_detected_after_ms"]["median"] <= 1010
    wait = LOGS["lock_waits_on"]["waits"][0]
    assert "still waiting for ShareLock on transaction" in wait["still_waiting"]
    assert "acquired ShareLock on transaction" in wait["acquired"]
    assert wait["details"][0].startswith("DETAIL:  Process holding the lock:")
    detected = LOGS["lock_waits_on"]["deadlocks"][0]
    assert "detected deadlock while waiting for ShareLock on transaction" in detected["detected"]
    assert "Wait queue" in detected["details"][0]


# ------------------------------------------------------------------ sources

# ------------------------------------------------------------------ follow-up cells (05)

def extra_summary(name: str) -> dict:
    return EXTRA_CELLS[name]["summary"]


def test_extra_probe_records_its_shape():
    assert EXTRA["runs_each"] == 5 and EXTRA["simultaneous_runs"] == 30
    assert EXTRA["gap_ms"] == 100 and EXTRA["ring_gap_ms"] == 50
    assert EXTRA["queue"] == {"jobs": 24, "workers": 4, "work_ms": 40}
    assert EXTRA["server_version"] == "16.2"
    assert len(EXTRA_CELLS) == 6


def test_extra_ring_of_four_prints_four_detail_lines_and_aborts_the_first_waiter():
    s = extra_summary("ring_of_four")
    assert s["victims"] == {"a": 5, "b": 0, "c": 0, "d": 0}
    assert s["sqlstates"] == ["40P01"] and s["detail_lines"] == [4]
    assert 1000 <= s["latency_ms"]["median"] <= 1020
    for run in EXTRA_CELLS["ring_of_four"]["runs"]:
        assert run["victim"] == "a" and len(run["a"]["detail"].splitlines()) == 4
        assert run["b"]["ok"] and run["c"]["ok"] and run["d"]["ok"]


def test_extra_simultaneous_30_has_both_sides_as_victim():
    s = extra_summary("simultaneous_30")
    assert s["runs"] == 30 and s["victims"]["a"] + s["victims"]["b"] == 30
    assert s["victims"]["a"] >= 5 and s["victims"]["b"] >= 5
    assert s["sqlstates"] == ["40P01"] and s["detail_lines"] == [2]
    assert 1000 <= s["latency_ms"]["median"] <= 1020


def test_extra_foreign_key_key_share_cycle_is_40p01_with_the_fk_context():
    s = extra_summary("fk_key_share")
    assert s["victims"] == {"a": 5, "b": 0}
    assert s["sqlstates"] == ["40P01"] and s["detail_lines"] == [2]
    assert s["after_error_sqlstates"] == ["25P02"]
    assert any("FOR KEY SHARE OF x" in context and 'relation "parent"' in context
               for context in s["contexts"])
    assert s["parents_after"] == [[10, 20]] and s["children_after"] == [[]]
    assert 1000 <= s["latency_ms"]["median"] <= 1020


def test_extra_skip_locked_queue_claims_each_job_once_with_four_in_flight():
    s = extra_summary("skip_locked_queue")
    assert s["done"] == [24] and s["pending"] == [0] and s["claimed"] == [24]
    assert s["unique_claimed"] == [24] and s["duplicates"] == [0] and s["error_runs"] == 0
    assert s["max_in_flight"] == [4]
    for run in EXTRA_CELLS["skip_locked_queue"]["runs"]:
        assert [w["jobs"] for w in run["by_worker"]] == [6, 6, 6, 6]


def test_extra_plain_for_update_queue_serialises_behind_the_first_row():
    s = extra_summary("for_update_queue")
    assert s["max_in_flight"] == [1]
    assert s["done"] == [24] and s["duplicates"] == [0] and s["error_runs"] == 0
    skip = extra_summary("skip_locked_queue")
    assert s["wall_ms"]["median"] > 3 * skip["wall_ms"]["median"]


def test_extra_repeatable_read_40001_leaves_the_transaction_at_25p02():
    s = extra_summary("rr_after_error")
    assert s["sqlstates"] == ["40001"] and s["after_error_sqlstates"] == ["25P02"]
    assert s["after_error_messages"] == [
        "current transaction is aborted, commands ignored until end of transaction block"]
    assert s["snapshot_balance"] == [100]
    assert 295 <= s["at_ms"]["median"] <= 310


def test_savepoint_locks_release_after_the_savepoint_and_keep_before_it():
    assert len(SP_LOCKS["runs"]) == 5 and SAVEPOINT_LOCKS["runs_each"] == 5
    s = SP_LOCKS["summary"]
    assert s["victims"] == ["a"] and s["sqlstates"] == ["40P01"]
    assert s["after_error_sqlstates"] == ["25P02"]
    assert s["while_waiting_id3_ok"] == [False] * 5
    assert s["while_waiting_id3_sqlstates"] == ["55P03"]
    assert s["rollback_to_savepoint_id3_ok"] == [True] * 5
    assert s["rollback_to_savepoint_id3_balance"] == [100]
    assert s["rollback_to_savepoint_id1_sqlstates"] == ["55P03"]
    assert s["rollback_to_savepoint_b_blocked"] == [True] * 5
    assert s["b_after"] == [True] * 5
    assert s["after_commit_id1_ok"] == [True] * 5
    assert s["after_commit_id1_balance"] == [90]
    assert s["balances"] == [[90, 110, 100]]
    assert 995 <= s["latency_ms"]["median"] <= 1020


def test_all_quotes_were_found():
    assert SOURCES["missing"] == []
    assert SOURCES["verified"] == SOURCES["total"] == 30
    kinds = {q["kind"] for q in SOURCES["quotes"]}
    assert kinds == {"doc", "src"}
    for quote in SOURCES["quotes"]:
        if quote["kind"] == "src":
            assert isinstance(quote["line"], int) and quote["line"] > 0
