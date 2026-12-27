"""The JSON every probe wrote: counts, messages and the relations the article quotes."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
CELLS = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))
AWAIT = json.loads((RESULTS / "03_awaitables.json").read_text(encoding="utf-8"))
CALLER = json.loads((RESULTS / "04_caller.json").read_text(encoding="utf-8"))
SPREAD = json.loads((RESULTS / "05_spread.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "06_sources.json").read_text(encoding="utf-8"))
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))
QUICKFIX = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
SNIPPETS = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
TIMING = json.loads((RESULTS / "12_timing.json").read_text(encoding="utf-8"))
AFTER = json.loads((RESULTS / "14_after_cancel.json").read_text(encoding="utf-8"))


def test_host_record():
    assert HOST["python"] == "3.12.16"
    assert HOST["kernel"] == "6.12.123-guest-1.2"
    assert HOST["uid"] == 1000 and HOST["machine"] == "x86_64"
    assert HOST["exceptions"]["cancelled_mro"] == "CancelledError -> BaseException -> object"
    assert HOST["exceptions"]["cancelled_is_baseexception"] is True
    assert HOST["exceptions"]["cancelled_is_exception"] is False
    assert HOST["exceptions"]["cancelled_is_concurrent"] is False
    assert HOST["exceptions"]["timeout_is_builtin"] is True
    assert "concurrent" not in HOST["exceptions"]["cf_cancelled_mro"].split(" -> ")[1]
    assert HOST["asyncio"]["has_cancelling"] is True and HOST["asyncio"]["has_uncancel"] is True
    assert HOST["sample"] == {"before_cancelled": False, "before_cancelling": 0, "caught": True,
                              "cancelling": 1, "cancel_return": True, "after_cancelled": True,
                              "after_cancelling": 1}


def test_cell_meta_and_outcomes():
    meta = CELLS["meta"]
    assert meta["cells"] == 32 and meta["runs_each"] == 5 and meta["calls"] == 160
    assert meta["groups"] == {"delivery": 8, "swallow": 8, "scope": 15, "leak": 1}
    assert meta["outcomes"] == {"CancelledError": 14, "NoException": 2, "returned": 10,
                                "TimeoutError": 2, "ValueError": 1, "ExceptionGroup": 2,
                                "warning": 1}
    assert meta["all_identical"] is True
    for name, cell in CELLS["cells"].items():
        assert cell["runs"] == 5 and cell["identical_runs"] == 5, name


def test_delivery_and_swallow_cells():
    cells = CELLS["cells"]
    assert cells["cancel_during_sleep"]["outcome"] == "CancelledError"
    assert cells["cancel_during_sleep"]["cancel_ret"] is True
    assert cells["cancel_during_sleep"]["cancelled"] is True
    assert cells["cancel_during_sleep"]["cancelling"] == 1
    assert cells["cancel_before_start"]["body_started"] is False
    assert cells["cancel_before_start"]["cancelled"] is True
    assert cells["cancel_after_done"]["cancel_ret"] is False
    assert cells["cancel_after_done"]["returned_value"] == "done-value"
    assert cells["cancel_during_sync_sleep"]["elapsed_min_ms"] >= 99.0
    sync = cells["cancel_during_sync_sleep"]
    assert 19.0 <= sync["request_at_min_ms"] <= 21.5
    assert 78.0 <= sync["after_request_min_ms"] <= sync["elapsed_min_ms"]
    assert sync["after_request_max_ms"] <= sync["elapsed_max_ms"]
    assert sync["past_await"] is False
    assert cells["cancel_with_message"]["msg"] == "draining"
    assert cells["cancel_with_message"]["arg_count"] == 1
    assert cells["cancel_twice"]["cancelling"] == 2
    assert cells["cancel_twice"]["second_cancel_ret"] is True
    assert cells["cancel_self_then_await"]["outcome"] == "returned"
    assert cells["cancel_self_then_await"]["cancelled"] is False
    assert cells["cancel_self_then_await"]["cancelling"] == 1
    assert cells["cancel_cleanup_finally"]["cleanup"] == "start end"
    assert cells["swallow_bare_except"]["outcome"] == "returned"
    assert cells["swallow_bare_except"]["returned_value"] == "swallowed"
    assert cells["swallow_bare_except"]["cancelled"] is False
    assert cells["swallow_bare_except"]["cancelling"] == 1
    assert cells["swallow_base_exception"]["returned_value"] == "swallowed"
    assert cells["catch_exception_only"]["outcome"] == "CancelledError"
    assert cells["catch_exception_only"]["cancelled"] is True
    assert cells["catch_reraise"]["cancelled"] is True and cells["catch_reraise"]["caught"] is True
    assert cells["catch_uncancel_return"]["cancelling"] == 0
    assert cells["catch_uncancel_return"]["cancelled"] is False
    assert cells["catch_uncancel_reraise"]["cancelled"] is True
    assert cells["catch_uncancel_reraise"]["cancelling"] == 0
    assert cells["swallow_keep_waiting"]["pending_after_50ms"] is True
    assert cells["swallow_keep_waiting"]["cancelled_after_50ms"] is False
    assert cells["swallow_keep_waiting"]["cancelling"] == 2
    assert cells["swallow_return_later"]["returned_value"] == "returned-after-delay"


def test_scope_and_leak_cells():
    cells = CELLS["cells"]
    assert cells["timeout_cm_expired"]["outcome"] == "TimeoutError"
    assert cells["timeout_cm_expired"]["cancelling"] == 0
    assert cells["timeout_cm_swallow"]["outcome"] == "returned"
    assert cells["timeout_cm_swallow"]["returned_value"] == "returned-inside-timeout"
    assert cells["timeout_cm_uncancel_return"]["uncancel_ret"] == 0
    assert cells["timeout_cm_outer_cancel"]["outcome"] == "CancelledError"
    assert cells["timeout_cm_outer_cancel"]["cancelled"] is True
    assert cells["timeout_cm_outer_cancel"]["cancelling"] == 1
    assert cells["wait_for_timeout"]["outcome"] == "TimeoutError"
    assert cells["wait_for_inner_swallows"]["returned_value"] == "late-result"
    assert cells["wait_for_inner_swallows"]["cancelling"] == 0
    assert cells["shield_outer_cancel"]["cancelled"] is True
    assert cells["shield_outer_cancel"]["inner_cancelled_now"] is False
    assert cells["shield_outer_cancel"]["inner_done_now"] is False
    assert cells["shield_outer_cancel"]["inner_finished_later"] is True
    assert cells["shield_outer_cancel"]["inner_cancelled_final"] is False
    assert cells["shield_normal"]["returned_value"] == "inner-done"
    assert cells["gather_outer_cancel"]["first_cancelled"] is True
    assert cells["gather_outer_cancel"]["second_cancelled"] is True
    assert cells["gather_outer_cancel"]["gathered_cancelled"] is False
    assert cells["gather_child_cancelled"]["outcome"] == "CancelledError"
    assert cells["gather_child_cancelled"]["msg"] == "child"
    assert cells["gather_child_cancelled"]["sibling_cancelled"] is False
    assert cells["gather_child_cancelled"]["sibling_done"] is False
    assert cells["gather_one_fails"]["outcome"] == "ValueError"
    assert cells["gather_one_fails"]["sibling_cancelled"] is False
    assert cells["gather_return_exceptions_child"]["returned_value"] == "CancelledError, ok"
    assert cells["taskgroup_one_fails"]["outcome"] == "ExceptionGroup"
    assert cells["taskgroup_one_fails"]["sub_count"] == 1
    assert cells["taskgroup_one_fails"]["siblings_cancelled"] is True
    assert cells["taskgroup_one_fails"]["msg"] == "unhandled errors in a TaskGroup (1 sub-exception)"
    assert cells["taskgroup_child_swallows"]["outcome"] == "ExceptionGroup"
    assert cells["taskgroup_child_swallows"]["elapsed_min_ms"] >= 100.0
    assert cells["taskgroup_child_self_cancel"]["outcome"] == "NoException"
    assert cells["taskgroup_child_self_cancel"]["child_cancelled"] is True
    assert cells["destroyed_pending"]["outcome"] == "warning"
    assert cells["destroyed_pending"]["message"] == "Task was destroyed but it is pending!"
    assert cells["destroyed_pending"]["warning_count"] == 1


def test_awaitables_caller_spread_and_timing():
    assert AWAIT["meta"] == {"cells": 10, "runs_each": 5, "calls": 50, "all_identical": True}
    for name, cell in AWAIT["cells"].items():
        assert cell["outcome"] == "CancelledError" and cell["cancelled"] is True, name
        assert cell["identical_runs"] == 5, name
    assert AWAIT["cells"]["gather_nested"]["children_cancelled"] is True
    assert AWAIT["cells"]["future_await"]["future_cancelled"] is True
    assert AWAIT["cells"]["lock_acquire"]["lock_locked"] is True
    assert AWAIT["cells"]["semaphore_acquire"]["semaphore_value"] == 0
    assert AWAIT["cells"]["run_in_executor"]["executor_thread_ms"] >= 90.0
    assert CALLER["meta"] == {"cells": 9, "runs_each": 5, "calls": 45, "all_identical": True}
    caller = CALLER["cells"]
    assert caller["await_cancelled_task"]["outcome"] == "CancelledError"
    assert caller["await_cancelled_task"]["caller_cancelling"] == 0
    assert caller["await_cancelled_task"]["caller_cancelled"] is False
    assert caller["await_cancelled_task_twice"]["second_await"] == "CancelledError"
    assert caller["result_after_cancel"]["outcome"] == "CancelledError"
    assert caller["result_before_delivery"]["outcome"] == "InvalidStateError"
    assert caller["result_before_delivery"]["pending_right_after_cancel"] is True
    assert caller["exception_after_cancel"]["outcome"] == "CancelledError"
    assert caller["cancel_after_done"]["cancel_ret"] is False
    assert caller["cancel_after_done"]["value_kept"] is True
    assert caller["cancelled_and_cancelling"]["cancelling"] == 1
    assert caller["await_from_other_task"]["waiter_cancelling"] == 0
    assert caller["await_from_other_task"]["waiter_cancelled"] is False
    assert caller["asyncio_run_leftover"]["bg_cleanup"] is True
    assert caller["asyncio_run_leftover"]["bg_cancelled"] is True
    assert caller["asyncio_run_leftover"]["bg_cancelling"] == 1
    assert SPREAD["meta"] == {"cells": 10, "sessions": 5, "runs_each": 5, "runs_total": 250}
    for name, cell in SPREAD["cells"].items():
        assert cell["runs"] == 25 and cell["min"] <= cell["median"] <= cell["max"], name
    medians = {name: cell["median"] for name, cell in SPREAD["cells"].items()}
    assert min(medians, key=medians.get) == "event_wait"
    assert max(medians, key=medians.get) == "gather_nested"
    assert TIMING["meta"] == {"cells": 10, "sessions": 5, "rounds_each": 9, "runs_total": 450}
    for name in ("explain_us", "gate_us", "from_text_us", "kind_of_us"):
        assert TIMING["cells"][name]["median_us"] < 100, name


def test_after_cancel_cells():
    meta = AFTER["meta"]
    assert meta == {"cells": 5, "runs_each": 5, "calls": 25, "all_identical": True}
    cells = AFTER["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5, name
    assert cells["cleanup_await_then_reraise"]["cleanup"] == "cleanup-start cleanup-end"
    assert cells["cleanup_await_then_reraise"]["cancelled"] is True
    assert cells["second_cancel_interrupts_cleanup"]["cleanup"] == "cleanup-start"
    assert cells["second_cancel_interrupts_cleanup"]["cancelling"] == 2
    assert cells["uncancel_then_continue_await"]["outcome"] == "returned"
    assert cells["uncancel_then_continue_await"]["uncancel_ret"] == 0
    assert cells["uncancel_then_continue_await"]["cancelled"] is False
    assert cells["shield_then_await_inner"]["returned_value"] == "inner-done"
    assert cells["shield_then_await_inner"]["cancelled"] is False
    assert cells["shield_then_await_inner"]["cancelling"] == 1
    assert cells["swallow_then_second_cancel"]["pending_after_50ms"] is True
    assert cells["swallow_then_second_cancel"]["cancelling"] == 2


def test_sources_and_module_records():
    assert SOURCES["total"] == 50 and SOURCES["verified"] == 50
    assert SOURCES["docs_total"] == 23 and SOURCES["source_total"] == 27
    assert SOURCES["missing"] == []
    assert MODULE["constants"] == {"kinds": 4, "scopes": 6, "gates": 13, "samples": 4}
    assert MODULE["from_text"] == {"kind": "CANCELLED", "message": "draining", "arg_count": 1,
                                   "class": "CancelledError"}
    assert "not a cancellation line" in MODULE["bad_text_error"]
    gates = {name: record["gate"] for name, record in MODULE["explains"].items()}
    assert gates == {
        "unhandled_cancel": "unhandled-cancel", "reraised_cancel": "reraised-cancel",
        "swallowed_cancel": "swallowed-cancel", "uncancel_kept": "uncancel-kept",
        "timeout_elapsed": "timeout-elapsed", "timeout_swallowed": "timeout-swallowed",
        "wait_for_late_result": "wait-for-late-result", "shield_orphan": "shield-orphan",
        "gather_children_cancelled": "gather-children-cancelled",
        "gather_propagated": "gather-propagated", "group_exception": "group-exception",
        "destroyed_pending": "destroyed-pending",
    }
    assert all(row["round_trip"] for row in MODULE["roundtrip"])
    assert len(MODULE["roundtrip"]) == 6
    assert MODULE["cli"]["plain"]["returncode"] == 0
    assert MODULE["cli"]["plain"]["stdout"].splitlines() == [
        "CANCELLED: gate unhandled-cancel",
        "CANCELLED: gate swallowed-cancel",
        "TIMEOUT: gate timeout-elapsed",
        "PENDING_DESTROYED: gate destroyed-pending",
    ]
    assert '"gate": "swallowed-cancel"' in MODULE["cli"]["json"]["stdout"]
    assert MODULE["cli"]["bad"]["returncode"] == 2


def test_quickfix_snippets_and_commands():
    assert QUICKFIX["meta"] == {"commands": 5, "runs_each": 5}
    assert all(row["identical_runs"] == 5 for row in QUICKFIX["commands"])
    assert SNIPPETS["meta"]["diff_lines"] == [17]
    assert SNIPPETS["meta"]["after_diff_lines"] == [17, 18, 19]
    assert SNIPPETS["files"]["before"]["identical_runs"] == 5
    assert SNIPPETS["files"]["after"]["identical_runs"] == 5
    assert SNIPPETS["files"]["before"]["stderr_last"] == "asyncio.exceptions.CancelledError"
    assert SNIPPETS["files"]["after"]["stdout"] == "cleanup ran\nshutdown complete"
    assert SNIPPETS["files"]["after"]["returncode"] == 0
