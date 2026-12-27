"""results/15_state_cases.json and the two log lines from_text() now reads (07_module.json)."""
from __future__ import annotations

import asyncio
import json
import pathlib

import cancelscope

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
STATE = json.loads((RESULTS / "15_state_cases.json").read_text(encoding="utf-8"))
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))


def test_state_cases_meta_and_identity():
    assert STATE["meta"] == {"cells": 8, "runs_each": 5, "calls": 40, "all_identical": True}
    for name, cell in STATE["cells"].items():
        assert cell["runs"] == 5 and cell["identical_runs"] == 5, name


def test_second_cancel_in_shield_handler():
    cell = STATE["cells"]["shield_second_cancel_in_handler"]
    # The guarded handler: the second cancel ends the outer task and leaves inner running.
    assert cell["outcome"] == "CancelledError"
    assert cell["cancelled"] is True and cell["cancelling"] == 2
    assert cell["inner_cancelled"] is False and cell["inner_result"] == "inner-done"
    # The plain handler awaits inner_task directly, so the second cancel cancels inner too.
    assert cell["plain_outcome"] == "CancelledError"
    assert cell["plain_cancelled"] is True and cell["plain_cancelling"] == 2
    assert cell["plain_inner_cancelled"] is True and cell["plain_inner_result"] == ""


def test_shield_handlers_measured():
    reraise = STATE["cells"]["shield_await_inner_reraise"]
    assert reraise["outcome"] == "CancelledError"
    assert reraise["cancelled"] is True and reraise["cancelling"] == 1
    assert reraise["inner_cancelled"] is False and reraise["inner_result"] == "inner-done"
    assert reraise["elapsed_min_ms"] >= 60.0
    kept = STATE["cells"]["shield_return_inner_uncancel"]
    assert kept["outcome"] == "returned" and kept["returned_value"] == "inner-done"
    assert kept["cancelled"] is False and kept["cancelling"] == 0
    assert kept["inner_cancelled"] is False
    # The returned-but-not-uncancelled handler (14_after_cancel.json) is the swallowed cancel.
    after = json.loads((RESULTS / "14_after_cancel.json").read_text(encoding="utf-8"))["cells"]
    swallowed = after["shield_then_await_inner"]
    assert swallowed["cancelled"] is False and swallowed["cancelling"] == 1
    exc = asyncio.CancelledError()
    assert cancelscope.gate(exc, {"cancelled": swallowed["cancelled"],
                                  "cancelling": swallowed["cancelling"],
                                  "returned": True}) == "swallowed-cancel"
    assert cancelscope.gate(exc, {"cancelled": reraise["cancelled"],
                                  "cancelling": reraise["cancelling"],
                                  "returned": False}) != "swallowed-cancel"
    assert cancelscope.gate(exc, {"cancelled": kept["cancelled"], "cancelling": kept["cancelling"],
                                  "returned": True}) == "uncancel-kept"


def test_cancelling_zero_and_one_cases():
    prior = STATE["cells"]["timeout_prior_cancel"]
    assert prior["outcome"] == "TimeoutError" and prior["swallowed"] is True
    assert prior["cancelling_at_entry"] == 1
    assert prior["cancelling"] == 1 and prior["cancelled"] is False
    normal = STATE["cells"]["normal_return_no_cancel"]
    assert normal["outcome"] == "returned" and normal["returned_value"] == "normal"
    assert normal["cancelling"] == 0 and normal["cancelled"] is False


def test_caller_cancel_paths_and_gather_list():
    try_except = STATE["cells"]["caller_try_except_cancel"]
    assert try_except["outcome"] == "returned"
    assert try_except["returned_value"] == "swallowed-outer"
    assert try_except["waiter_cancelled"] is False and try_except["waiter_cancelling"] == 1
    assert try_except["worker_cancelled"] is True
    gather = STATE["cells"]["caller_gather_keeps_cancel"]
    assert gather["outcome"] == "CancelledError"
    assert gather["waiter_cancelled"] is True and gather["waiter_cancelling"] == 1
    assert gather["worker_cancelled"] is True
    hidden = STATE["cells"]["gather_hides_real_exception"]
    assert hidden["outcome"] == "returned"
    assert hidden["returned_value"] == "ValueError: cleanup failed"
    assert hidden["cancelled"] is False and hidden["cancelling"] == 1


def test_from_text_log_lines_recorded():
    rows = MODULE["from_text_log"]
    assert [row["line"] for row in rows] == [
        "  | ExceptionGroup: unhandled errors in a TaskGroup (1 sub-exception)",
        "ERROR:asyncio:Task was destroyed but it is pending!",
    ]
    assert [row["kind"] for row in rows] == ["GROUP", "PENDING_DESTROYED"]
    assert [row["gate"] for row in rows] == ["group-exception", "destroyed-pending"]
    for row in rows:
        exc = cancelscope.from_text(row["line"])
        assert cancelscope.kind_of(exc) == row["kind"]
        assert cancelscope.gate(exc) == row["gate"]
