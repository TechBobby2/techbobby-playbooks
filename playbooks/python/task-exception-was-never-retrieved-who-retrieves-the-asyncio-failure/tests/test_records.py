"""The recorded JSON files: every cell's runs read back and checked against each other."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RESULTS = HERE / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


HOST = load("01_host.json")
RETRIEVAL = load("02_retrieval.json")
LOOP = load("03_loop.json")
HANDLER = load("04_handler.json")
AWAIT = load("05_await_cancel.json")
EAGER = load("07_eager.json")
PENDING = load("08_pending_refs.json")
R = RETRIEVAL["cells"]
L = LOOP["cells"]
H = HANDLER["cells"]
A = AWAIT["cells"]
E = EAGER["cells"]
P = PENDING["cells"]


# ------------------------------------------------------------------ host and counts
def test_host_records_the_interpreter_and_the_task_class_that_ran():
    assert HOST["python"] == "3.12.16"
    assert HOST["implementation"] == "CPython"
    assert HOST["task_class"] == "_asyncio.Task"
    assert HOST["future_class"] == "_asyncio.Future"
    assert HOST["py_task_class"] == "asyncio.tasks.Task"
    assert HOST["debug_default"] is False
    assert HOST["gc_thresholds"] == [700, 10, 10]
    assert HOST["cpus"] == 4


def test_every_cell_ran_thirty_five_fresh_interpreters_and_there_are_36():
    for record in (RETRIEVAL, LOOP, HANDLER, AWAIT, EAGER):
        assert record["runs_each"] == 35
    for cells in (R, L, H, A, E):
        for name, cell in cells.items():
            assert len(cell["runs"]) == 35, name
            assert cell["summary"]["runs"] == 35, name
    assert len(R) == 17 and len(L) == 8 and len(H) == 3 and len(A) == 3 and len(E) == 5
    assert len(R) + len(L) + len(H) + len(A) + len(E) == 36
    total_runs = sum(len(cell["runs"]) for cells in (R, L, H, A, E) for cell in cells.values())
    assert total_runs == 1260


# ------------------------------------------------------------------ retrieval controls
def test_the_eight_retrieval_controls_never_log_a_warning():
    for name in ("await_task", "exception_call", "result_call", "callback_reads",
                 "gather_awaited", "gather_return_exceptions", "taskgroup_caught",
                 "double_await"):
        assert R[name]["summary"]["warnings_counts"] == [0] * 35, name


def test_retrieved_values_are_the_same_exception_object():
    assert R["exception_call"]["summary"]["extras_first"]["value"] == "ValueError('boom')"
    assert R["callback_reads"]["summary"]["extras_first"]["callback_exc"] == \
        "ValueError('boom')"
    assert R["gather_return_exceptions"]["summary"]["extras_first"]["types"] == \
        ["ValueError", "ValueError"]
    assert R["taskgroup_caught"]["summary"]["extras_first"]["group_n"] == 2
    assert R["double_await"]["summary"]["extras_first"]["caught"] == 2


def test_cancel_on_a_finished_task_returns_false_and_silences_the_warning():
    cell = R["cancel_after_done"]
    assert cell["summary"]["warnings_counts"] == [0] * 35
    assert cell["summary"]["extras_first"]["cancel_returned"] is False
    assert all(run["warnings"] == 0 for run in cell["runs"])


# ------------------------------------------------------------------ warnings and timing
def test_a_discarded_task_warns_in_the_same_loop_step_as_the_failure():
    cell = R["bare"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "Task exception was never retrieved"
    assert summary["keys"] == "exception,future,message"
    assert summary["future_type"] == "Task"
    assert summary["exc_type"] == "ValueError" and summary["exc_msg"] == "boom"
    assert summary["delta_ms"]["max"] < 1.0
    assert summary["delta_ms"]["min"] >= 0
    assert summary["source_frames"] == 0
    for run in cell["runs"]:
        assert "name='Task-2'" in run["repr"] and "coro=<fail()" in run["repr"]
        assert "exception=ValueError('boom')>" in run["repr"]


def test_a_task_that_fails_after_an_await_warns_at_the_raise_not_at_creation():
    cell = R["bare_late"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["delta_ms"]["max"] < 1.0
    for run in cell["runs"]:
        assert run["handler_t"] < run["resume_t"]
        assert run["raise_t"] >= 45.0
        assert 0 <= run["handler_t"] - run["raise_t"] < 1.0


def test_a_kept_reference_moves_the_warning_to_the_drop_fifty_ms_later():
    cell = R["kept_then_del"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert 45.0 <= summary["kept_ms"]["min"] <= summary["kept_ms"]["max"] <= 60.0
    assert summary["delta_ms"]["max"] < 1.0
    for run in cell["runs"]:
        assert run["handler_t"] > 40.0


def test_a_done_callback_that_ignores_the_task_still_warns_at_the_drop():
    cell = R["callback_ignores"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["extras_first"]["callback_recorded"] == 1
    assert 15.0 <= summary["kept_ms"]["min"] <= summary["kept_ms"]["max"] <= 30.0
    assert summary["delta_ms"]["max"] < 1.0


def test_a_discarded_gather_logs_the_gathering_future_once():
    for name in ("gather_discarded", "gather_kept_then_del"):
        cell = R[name]
        summary = cell["summary"]
        assert summary["warnings_counts"] == [1] * 35, name
        assert summary["message"] == "_GatheringFuture exception was never retrieved", name
        assert summary["future_type"] == "_GatheringFuture", name
        assert summary["repr"] == "<_GatheringFuture finished exception=ValueError('boom')>", \
            name
        assert summary["keys"] == "exception,future,message", name
    assert 45.0 <= R["gather_kept_then_del"]["summary"]["kept_ms"]["min"]
    assert R["gather_kept_then_del"]["summary"]["kept_ms"]["max"] <= 60.0


def test_shield_cancelled_early_still_warns_for_the_inner_task():
    cell = R["shield_cancelled"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "Task exception was never retrieved"
    assert summary["exc_msg"] == "shield-boom"
    assert summary["delta_ms"]["max"] < 1.0
    for run in cell["runs"]:
        assert run["outer_cancelled"] == 1
        assert run["raise_t"] >= 45.0 and run["handler_t"] < 60.0


def test_debug_mode_adds_source_traceback_to_the_context():
    cell = R["bare_debug"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["keys"] == "exception,future,message,source_traceback"
    assert all(run["source_frames"] == 10 for run in cell["runs"])
    for run in cell["runs"]:
        assert "created at /usr/local/lib/python3.12/asyncio/tasks.py:420" in run["repr"]


# ------------------------------------------------------------------ loop lifecycle
def test_asyncio_run_cancels_a_pending_task_silently():
    cell = L["run_exit_pending"]
    assert cell["summary"]["warnings_counts"] == [0] * 35
    assert cell["summary"]["post_first"] == {"task_cancelled": True, "task_done": True}


def test_a_task_that_refuses_cancellation_gets_the_shutdown_message():
    cell = L["run_exit_stubborn"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "unhandled exception during asyncio.run() shutdown"
    assert summary["keys"] == "exception,message,task"
    assert summary["exc_msg"] == "refused-cancel"
    assert summary["delta_ms"]["max"] < 1.0
    assert summary["post_first"] == {"task_cancelled": False, "task_done": True}


def test_a_pending_task_in_a_cycle_is_destroyed_by_gc():
    cell = L["queue_gc"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "Task was destroyed but it is pending!"
    assert summary["keys"] == "message,task"
    assert summary["exc_type"] is None
    assert "<Task pending name='Task-2' coro=<qworker()" in summary["repr"]
    assert 0.5 <= summary["delta_ms"]["min"] <= summary["delta_ms"]["max"] <= 5.0
    for run in cell["runs"]:
        kinds = [event["kind"] for event in run["events"]]
        assert kinds.index("handler") < kinds.index("collect") < kinds.index("resume")


def test_a_manual_loop_run_until_complete_also_warns_at_the_raise():
    cell = L["run_until_complete"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "Task exception was never retrieved"
    assert summary["delta_ms"]["max"] < 1.0
    kinds = [event["kind"] for event in cell["runs"][0]["events"]]
    assert kinds.index("handler") < kinds.index("resume")
    assert "before_close" in kinds and "after_close" in kinds


def test_a_reference_kept_until_process_exit_warns_after_the_run_has_returned():
    cell = L["kept_until_exit"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "Task exception was never retrieved"
    assert summary["stderr_sequence"] == ["TB_AFTER_RUN",
                                          "TB_HANDLER Task exception was never retrieved"]
    assert summary["handler_after_run"] is True


def test_clearing_the_list_after_the_run_warns_at_the_clear():
    cell = L["kept_after_run_cleared"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["delta_ms"]["max"] < 1.0
    kinds = [event["kind"] for event in cell["runs"][0]["events"]]
    assert kinds.index("after_run") < kinds.index("handler") < kinds.index("cleared")


def test_an_eager_task_failure_waits_for_the_cycle_collector():
    for name in ("eager_discarded", "eager_kept_del"):
        cell = L[name]
        summary = cell["summary"]
        assert summary["warnings_counts"] == [1] * 35, name
        assert summary["message"] == "Task exception was never retrieved", name
        assert summary["delta_ms"]["max"] < 5.0, name
        assert "coro=" not in summary["repr"], name
        events = cell["runs"][0]["events"]
        kinds = [event["kind"] for event in events]
        assert kinds.index("before_collect") < kinds.index("handler") < \
            kinds.index("resume"), name
    kept = L["eager_kept_del"]["runs"][0]["events"]
    assert any(event["kind"] == "after_create" and event["done"] is True for event in kept)


# ------------------------------------------------------------------ default handler
def test_the_default_handler_logs_an_error_record_on_the_asyncio_logger():
    summary = H["default_logger"]["summary"]
    record = summary["logrecord_first"]
    assert record["name"] == "asyncio" and record["level"] == "ERROR"
    assert record["first_line"] == "Task exception was never retrieved"
    assert record["has_exc_info"] is True and record["exc_type"] == "ValueError"
    assert record["second_line"].startswith("future: <Task finished name='Task-2'")


def test_default_stderr_is_the_message_then_repr_then_traceback():
    cell = H["default_stderr"]
    assert cell["summary"]["stderr_lines"] == {"median": 6, "min": 6, "max": 6, "n": 35}
    for run in cell["runs"]:
        lines = run["stderr_text"].splitlines()
        assert lines[0] == "Task exception was never retrieved"
        assert lines[1].startswith("future: <Task finished name='Task-2'")
        assert lines[2] == "Traceback (most recent call last):"
        assert lines[-1] == "ValueError: boom"


def test_a_custom_handler_replaces_the_default_log_and_stderr_stays_empty():
    cell = H["custom_handler_suppresses"]
    assert cell["summary"]["warnings_counts"] == [1] * 35
    assert cell["summary"]["stderr_lines"] == {"median": 0, "min": 0, "max": 0, "n": 35}
    assert all(run["stderr_text"] == "" for run in cell["runs"])


# ------------------------------------------------------------------ await cancellation
def test_await_cancel_direct_cancels_the_inner_task_and_logs_nothing():
    cell = A["await_cancel_direct"]
    assert cell["summary"]["warnings_counts"] == [0] * 35
    first = cell["summary"]["extras_first"]
    assert first["cancel_returned"] is True
    assert first["await_cancelled"] == 1
    assert first["state"] == {"inner_done": True, "inner_cancelled": True,
                              "outer_done": True, "outer_cancelled": True}
    for run in cell["runs"]:
        assert run["state"]["inner_cancelled"] is True
        assert "handler" not in run["event_kinds"]


def test_await_cancel_stubborn_delivers_the_inner_exception_to_the_cancelled_awaiter():
    cell = A["await_cancel_stubborn"]
    assert cell["summary"]["warnings_counts"] == [0] * 35
    first = cell["summary"]["extras_first"]
    assert first["cancel_returned"] is True
    assert first["outer_value_error"] == "stubborn-boom"
    assert first["state"] == {"inner_done": True, "inner_cancelled": False,
                              "outer_done": True, "outer_cancelled": False}
    for run in cell["runs"]:
        assert run["event_kinds"] == ["cancel", "cancel_caught", "raise",
                                      "outer_value_error", "states"]


def test_await_cancel_wait_leaves_the_inner_task_running_and_warns_at_the_raise():
    cell = A["await_cancel_wait"]
    summary = cell["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["message"] == "Task exception was never retrieved"
    assert summary["exc_msg"] == "wait-boom" and summary["exc_type"] == "ValueError"
    assert summary["future_type"] == "Task"
    assert summary["delta_ms"]["max"] < 1.0
    assert summary["extras_first"]["await_cancelled"] == 1
    assert summary["extras_first"]["cancel_returned"] is True
    for run in cell["runs"]:
        kinds = run["event_kinds"]
        assert kinds.index("cancel") < kinds.index("drop") < kinds.index("raise") < \
            kinds.index("handler") < kinds.index("resume")


# ------------------------------------------------------------------ eager factory graph
def test_the_eager_controls_free_the_task_without_a_collect():
    for name in ("eager_loop_create", "eager_ensure_future"):
        summary = E[name]["summary"]
        assert summary["warnings_counts"] == [1] * 35, name
        assert summary["message"] == "Task exception was never retrieved", name
        assert summary["delta_ms"]["max"] < 1.0, name
        assert summary["extras_first"]["handler_before_collect"] is None, name
        assert "coro=" not in summary["repr"], name
        for run in E[name]["runs"]:
            kinds = run["event_kinds"]
            assert kinds.index("raise") < kinds.index("handler") < kinds.index("resume"), name


def test_an_eager_task_that_suspends_warns_at_the_raise_not_at_the_collect():
    summary = E["eager_after_suspend"]["summary"]
    assert summary["warnings_counts"] == [1] * 35
    assert summary["exc_msg"] == "boom"
    assert summary["delta_ms"]["max"] < 1.0
    assert summary["extras_first"]["handler_before_collect"] is True
    assert summary["extras_first"]["collected"] == 0
    for run in E["eager_after_suspend"]["runs"]:
        kinds = run["event_kinds"]
        assert kinds.index("raise") < kinds.index("handler") < kinds.index("before_collect")


def test_eager_refs_finds_the_create_task_frame_and_plain_refs_does_not():
    refs = E["eager_refs"]["summary"]["extras_first"]
    plain = E["plain_refs"]["summary"]["extras_first"]
    assert refs["frames"] == [{"func": "create_task", "file": "tasks.py", "line": 425,
                               "holds": ["task"]}]
    assert plain["frames"] == []
    assert refs["chain"][:5] == ["fail@case.py", "factory@tasks.py",
                                 "create_task@base_events.py", "create_task@tasks.py",
                                 "scenario@case.py"]
    assert plain["chain"][:3] == ["fail@case.py", "_run@events.py",
                                  "_run_once@base_events.py"]
    assert "create_task@tasks.py" not in plain["chain"]
    assert refs["handler_before_collect"] is False and refs["handler_during_collect"] is True
    assert plain["handler_before_collect"] is True
    assert refs["collected"] == 11 and plain["collected"] == 0
    assert refs["done_at_create"] is True and plain["done_at_wait"] is True
    for run in E["eager_refs"]["runs"]:
        kinds = run["event_kinds"]
        assert kinds.index("before_collect") < kinds.index("handler") < kinds.index("collect")
        assert run["frames"] == refs["frames"]
    for run in E["plain_refs"]["runs"]:
        kinds = run["event_kinds"]
        assert kinds.index("handler") < kinds.index("before_collect")
        assert run["frames"] == []


# ------------------------------------------------------------------ pending referrers
def test_the_pending_referrer_check_is_stable_across_thirty_five_runs():
    assert PENDING["runs_each"] == 35
    assert len(P) == 2
    for name, cell in P.items():
        assert len(cell["runs"]) == 35, name
        assert all(cell["summary"]["all_runs_match"].values()), name


def test_a_queue_pending_task_is_held_by_its_own_waiter_cycle():
    summary = P["queue_cycle"]["summary"]
    assert summary["direct_referrer_names"] == ["task_wakeup"]
    assert summary["callback_self_is_task"] is True
    assert summary["waiter_kind"] == "Future"
    assert summary["future_referrer_kinds"] == ["FutureIter", "coroutine", "deque"]
    assert summary["held_by_getters"] is True
    assert summary["held_by_loop_heap"] is False
    assert summary["ready_handles"] == 0 and summary["scheduled_handles"] == 0
    assert summary["alive_after_del_and_gc"] is False and summary["collected"] == 1
    assert summary["contexts"] == ["Task was destroyed but it is pending!"]


def test_a_sleep_pending_task_is_held_by_a_timer_handle_in_the_loop_schedule():
    summary = P["sleep_timer"]["summary"]
    assert summary["direct_referrer_names"] == ["task_wakeup"]
    assert summary["callback_self_is_task"] is True
    assert summary["waiter_kind"] == "Future"
    assert summary["future_referrer_kinds"] == ["FutureIter", "coroutine"]
    assert summary["held_by_getters"] is False
    assert summary["held_by_loop_heap"] is True
    assert summary["heap_handle_kind"] == "TimerHandle"
    assert summary["ready_handles"] == 0 and summary["scheduled_handles"] == 1
    assert summary["alive_after_del_and_gc"] is True and summary["collected"] == 0
    assert summary["contexts"] == []
