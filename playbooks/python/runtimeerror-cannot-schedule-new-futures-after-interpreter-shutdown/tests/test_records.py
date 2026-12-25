"""The JSON records agree with each other and with the module."""
from __future__ import annotations

import json
import pathlib

import executorshield as shield

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_meta_counts():
    assert load("02_messages.json")["meta"] == {"cells": 14, "runs_each": 5, "runs_total": 70}
    assert load("03_explicit.json")["meta"]["cells"] == 10
    assert load("04_drain.json")["meta"]["cells"] == 6
    assert load("05_interpreter.json")["meta"] == {"cells": 12, "runs_each": 5, "runs_total": 60}
    assert load("06_process.json")["meta"]["cells"] == 7
    assert load("07_asyncio.json")["meta"]["cells"] == 6
    assert load("08_diagnostics.json")["meta"]["cells"] == 7
    assert load("12_timing.json")["meta"] == {"cells": 7, "sessions": 5, "rounds_each": 9,
                                              "runs_total": 315}
    assert load("06_process.json")["meta"] == {"cells": 7, "runs_each": 5, "cancel_runs": 30,
                                              "runs_total": 60}
    assert load("14_contention.json")["meta"]["cells"] == 6


def test_every_message_cell_identical_and_classified_by_module():
    cells = load("02_messages.json")["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5, name
        assert cell["runs"] == 5, name
        assert cell["kind"] == shield.classify(cell["message"]), name


def test_every_explicit_cell_identical():
    for name, cell in load("03_explicit.json")["cells"].items():
        assert cell["identical_runs"] == 5, name
        if name == "submit_before_shutdown_control":
            assert cell["ok"] is True and cell["value"] == 7
        elif name == "shutdown_twice_returns":
            assert cell["ok"] is True
        else:
            assert cell["ok"] is False and cell["type"] == "RuntimeError", name
            assert cell["message"] == "cannot schedule new futures after shutdown", name


def test_drain_results():
    cells = load("04_drain.json")["cells"]
    assert cells["wait_true"]["done_after"] is True
    assert cells["wait_true"]["elapsed_median_ms"] >= 45
    assert cells["wait_false"]["future_done_now"] is False
    assert cells["wait_false"]["result_late"] == 1
    assert cells["wait_false_queued_all_run"]["ok_count"] == 4
    assert cells["cancel_futures_wait_false"]["ok_count"] == 1
    assert cells["cancel_futures_wait_false"]["cancelled_count"] == 3
    assert cells["cancel_futures_wait_true"]["elapsed_median_ms"] >= 25
    for cell in cells.values():
        assert cell["identical_runs"] == 5


def test_interpreter_flags_and_messages():
    cells = load("05_interpreter.json")["cells"]
    assert cells["atexit_used_executor"]["message"] == "cannot schedule new futures after shutdown"
    assert cells["atexit_unused_executor"]["message"] == (
        "cannot schedule new futures after interpreter shutdown")
    assert cells["atexit_unused_executor"]["self_shutdown"] is False
    assert cells["daemon_submit_used_executor"]["self_shutdown"] is False
    assert cells["daemon_submit_used_executor"]["message"] == (
        "cannot schedule new futures after interpreter shutdown")
    for name in ("atexit_used_executor", "atexit_unused_executor", "daemon_submit_used_executor"):
        assert cells[name]["is_finalizing"] is False, name
    assert cells["non_daemon_thread_waited"]["elapsed_median_ms"] >= 70
    assert cells["non_daemon_submit_after_main"]["message"] == (
        "cannot schedule new futures after shutdown")
    assert cells["non_daemon_submit_after_main"]["self_shutdown"] is True
    assert cells["non_daemon_submit_after_main"]["is_finalizing"] is False
    for name in ("non_daemon_submit_unused_executor", "non_daemon_submit_busy_executor"):
        assert cells[name]["message"] == "cannot schedule new futures after interpreter shutdown"
        assert cells[name]["self_shutdown"] is False, name
        assert cells[name]["is_finalizing"] is False, name
    assert cells["non_daemon_thread_joined"]["ok"] is True
    assert cells["non_daemon_thread_joined"]["value"] == 7
    assert cells["atexit_new_executor_lazy"]["message"] == "can't register atexit after shutdown"


def test_process_and_asyncio_records():
    process = load("06_process.json")["cells"]
    assert process["explicit_shutdown_submit"]["message"] == (
        "cannot schedule new futures after shutdown")
    assert process["atexit_unused_executor"]["message"] == (
        "cannot schedule new futures after interpreter shutdown")
    assert process["atexit_used_executor"]["message"] == (
        "cannot schedule new futures after shutdown")
    assert "BrokenProcessPool" in process["broken_process_pool"]["first_error"]
    cancel = process["cancel_futures_immediate"]
    assert cancel["runs"] == 30 and len(cancel["ran_samples"]) == 30
    assert sum(cancel["ran_distribution"].values()) == 30
    assert sum(cancel["cancelled_distribution"].values()) == 30
    assert all(ran + cancelled == cancel["submitted"]
               for ran, cancelled in zip(cancel["ran_samples"], cancel["cancelled_samples"]))
    assert cancel["ran_min"] == min(cancel["ran_samples"]) <= cancel["ran_max"] == max(
        cancel["ran_samples"])
    assert 1 <= cancel["ran_min"] and cancel["ran_max"] <= cancel["submitted"] - 1
    asyncio_cells = load("07_asyncio.json")["cells"]
    assert asyncio_cells["shutdown_run_in_executor"]["message"] == "Executor shutdown has been called"
    assert asyncio_cells["shutdown_to_thread"]["message"] == "Executor shutdown has been called"
    assert asyncio_cells["after_asyncio_run_loop_closed"]["loop_closed"] is True
    assert asyncio_cells["pending_to_thread_at_run_exit"]["cancelled"] is True
    timeout = asyncio_cells["shutdown_timeout_warning"]
    assert "0.03 seconds" in timeout["warning"]
    assert timeout["task_done"] is False and timeout["task_done_late"] is True


def test_contention_records():
    record = load("14_contention.json")
    assert record["meta"]["threads"] == [1, 4, 8]
    assert record["meta"]["sessions"] == 5 and record["meta"]["rounds_each"] == 9
    assert record["meta"]["calls_per_thread"] == 200
    cells = record["cells"]
    assert sorted(cells) == ["gate_1t", "gate_4t", "gate_8t", "raw_1t", "raw_4t", "raw_8t"]
    for name, cell in cells.items():
        assert cell["rounds"] == 45, name
        assert 0 < cell["min_us"] <= cell["median_us"] <= cell["max_us"], name
        assert cell["session_low_us"] <= cell["session_high_us"], name
        assert 50_000 <= cell["submit_calls_per_s"] <= 2_000_000, name
        assert cell["submit_calls_per_s"] == cell["submit_calls_per_s"], name
    for threads in (1, 4, 8):
        raw = cells[f"raw_{threads}t"]
        gate = cells[f"gate_{threads}t"]
        assert raw["threads"] == gate["threads"] == threads
        assert gate["median_us"] >= raw["median_us"] * 0.9, threads
        assert gate["submit_calls_per_s"] >= raw["submit_calls_per_s"] * 0.5, threads


def test_guard_record_and_quickfix_record():
    guard = load("10_guard.json")
    assert guard["plain_exit"] == 0 and guard["json_exit"] == 0
    assert "after-interpreter-shutdown" in guard["plain"]
    assert guard["explains"]["kinds"]["broken_pool"] == "brokenprocesspool"
    assert guard["demo"]["gate_results"] == [1, 2, 3, 4]
    assert guard["demo"]["late_submit_is_none"] is True
    assert guard["demo"]["stats"]["submitted"] == 4
    assert guard["demo"]["stats"]["rejected"] == 1
    assert "ThreadPoolExecutor, not ProcessPoolExecutor" in guard["demo"]["join_process_error"]
    race = guard["close_race"]
    assert race["runs"] == 5
    assert race["all_in_task_submit_none"] is True and race["all_late_submit_none"] is True
    assert race["close_elapsed_median_ms"] >= 100
    assert race["in_task_submit_elapsed_max_ms"] < 50
    assert race["late_submit_median_us"] < 500
    quickfix = load("11_quickfix.json")
    assert all(row["identical_runs"] == 5 and row["status"] == 0
               for row in quickfix["commands"])
    assert len(quickfix["commands"]) == 5
    snippets = load("15_snippets.json")
    before, after = snippets["files"]["before"], snippets["files"]["after"]
    assert before["identical_runs"] == 5 and before["returncode"] == 0
    assert before["stderr_last"] == "RuntimeError: cannot schedule new futures after interpreter shutdown"
    assert before["stdout"] == ""
    assert before["stderr_first"] == "Exception in thread Thread-1 (worker):"
    assert after["identical_runs"] == 5 and after["returncode"] == 0
    assert after["stdout"] == "2" and after["stderr"] == ""


def test_sources_all_verified_and_preexisting_clean():
    sources = load("09_sources.json")
    assert sources["total"] == sources["verified"] == 41
    assert sources["missing"] == []
    assert sources["docs_total"] == 15 and sources["source_total"] == 26
    pre = load("13_preexisting.json")
    assert pre["core_hits"] == [] and pre["slug_collision"] is False
    assert pre["title_collision"] is False
    assert pre["total_posts"] == 90
