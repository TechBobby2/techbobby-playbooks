from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["kernel"].startswith("6.12")
    assert host["cpus"] == 4
    assert host["default_selector"] == "EpollSelector"
    assert host["policy"] == "_UnixDefaultEventLoopPolicy"
    assert host["event_loop_class"] == "_UnixSelectorEventLoop"


def test_contexts_counts():
    record = load("02_contexts")
    summary = record["summary"]
    assert record["order"] == ["fresh_main", "after_run", "after_set_none", "closed_current",
                               "inside_coroutine", "worker_thread", "worker_with_loop",
                               "worker_sets_loop"]
    assert summary["cases"] == 8 and summary["runs_each"] == 5
    assert summary["total_runs"] == 40
    assert summary["identical_cells"] == 8
    assert summary["raised_cases"] == 4 and summary["returned_cases"] == 4
    assert summary["fresh_main_same_object"] is True
    assert summary["fresh_main_warning"] == "There is no current event loop"
    assert summary["fresh_main_warning_count"] == 1
    assert summary["after_run_message"] == "There is no current event loop in thread 'MainThread'."
    assert summary["set_none_message"] == "There is no current event loop in thread 'MainThread'."
    assert summary["closed_current_is_closed"] is True
    assert summary["closed_current_same_object"] is True
    assert summary["inside_same_object"] is True and summary["inside_is_running"] is True
    assert summary["worker_message"] == "There is no current event loop in thread 'probe-worker'."
    assert summary["worker_sets_message"] == "There is no current event loop in thread 'MainThread'."


def test_contexts_cells():
    cells = load("02_contexts")["cells"]
    assert cells["fresh_main"]["outcome"] == "returned"
    assert cells["fresh_main"]["warning_category"] == "DeprecationWarning"
    assert cells["fresh_main"]["is_closed"] is False
    assert cells["after_run"]["outcome"] == "raised" and cells["after_run"]["exc"] == "RuntimeError"
    assert cells["worker_thread"]["outcome"] == "raised"
    assert cells["worker_thread"]["thread"] == "probe-worker"
    assert "worker=ok worker_same=True" in cells["worker_with_loop"]["detail"]
    assert cells["closed_current"]["detail"] == "run_until_complete='Event loop is closed'"
    assert cells["worker_sets_loop"]["outcome"] == "raised"


def test_policy_counts_and_fields():
    record = load("03_policy")
    summary = record["summary"]
    assert record["order"] == ["first_call_warns_once", "run_then_get", "get_then_run_orphan",
                               "closed_run_error", "set_none_then_get", "nested_run",
                               "runner_two_runs", "run_twice"]
    assert summary["cases"] == 8 and summary["total_runs"] == 40
    assert summary["identical_cells"] == 8
    assert summary["first_warning_count"] == 1
    assert summary["first_warning"] == "There is no current event loop"
    assert summary["first_warning_category"] == "DeprecationWarning"
    assert summary["after_run_message"] == "There is no current event loop in thread 'MainThread'."
    assert summary["orphan_open"] is True
    assert summary["closed_run_message"] == "Event loop is closed"
    assert summary["nested_message"] == "asyncio.run() cannot be called from a running event loop"
    assert summary["runner_same_loop"] is True and summary["runner_closed"] is True
    assert summary["runner_after_message"] == ("RuntimeError: There is no current event loop "
                                               "in thread 'MainThread'.")
    assert summary["run_twice_message"] == "There is no current event loop in thread 'MainThread'."


def test_policy_cells():
    cells = load("03_policy")["cells"]
    assert cells["first_call_warns_once"]["same_object"] is True
    assert cells["closed_run_error"]["is_closed"] is True
    assert cells["closed_run_error"]["same_object"] is True
    assert cells["runner_two_runs"]["is_closed"] is True
    assert cells["runner_two_runs"]["same_object"] is True
    assert cells["get_then_run_orphan"]["old_open"] is True


def test_threads_counts():
    record = load("04_threads")
    summary = record["summary"]
    assert record["order"] == ["worker_get", "two_workers", "worker_own_loop",
                               "worker_asyncio_run", "threadpool_worker", "to_thread_worker",
                               "two_loops_isolated"]
    assert summary["cases"] == 7 and summary["total_runs"] == 35
    assert summary["identical_cells"] == 7
    assert summary["worker_message"] == "There is no current event loop in thread 'worker-a'."
    assert summary["worker_a_message"] == "There is no current event loop in thread 'worker-a'."
    assert summary["worker_b_message"] == "There is no current event loop in thread 'worker-b'."
    assert summary["worker_own_same"] is True
    assert summary["worker_own_after"] == ("RuntimeError: There is no current event loop "
                                           "in thread 'MainThread'.")
    assert summary["threadpool_message"] == ("There is no current event loop in thread "
                                              "'ThreadPoolExecutor-0_0'.")
    assert summary["to_thread_message"] == "There is no current event loop in thread 'asyncio_0'."
    assert summary["isolated_same"] is True


def test_cost_record():
    record = load("05_cost")
    summary = record["summary"]
    assert record["order"] == ["get_event_loop", "run_until_complete", "asyncio_run",
                               "new_event_loop_close", "runner_new", "runner_reuse"]
    assert summary["methods"] == 6 and summary["reps"] == 5
    assert summary["total_runs"] == 30 and summary["calls"] == 1000
    assert record["resources"]["fd_delta"] == 3
    assert record["resources"]["fd_restored"] is True
    assert record["resources"]["fd_eventpoll"] == 1
    assert record["resources"]["fd_sockets"] == 2
    assert record["resources"]["fd_owner_attrs"] == ["_selector", "_ssock", "_csock"]
    assert record["resources"]["fd_types_identical"] == 5
    assert summary["total_calls"] == 30000
    rows = record["rows"]
    assert rows["get_event_loop"]["median_us_each"] < rows["run_until_complete"]["median_us_each"]
    assert rows["run_until_complete"]["median_us_each"] < rows["runner_reuse"]["median_us_each"]
    assert rows["runner_reuse"]["median_us_each"] < rows["asyncio_run"]["median_us_each"]
    assert rows["new_event_loop_close"]["median_us_each"] < rows["runner_new"]["median_us_each"]
    for method in record["order"]:
        row = rows[method]
        assert row["calls"] == 1000 and row["reps"] == 5
        assert len(row["samples_ms"]) == 5
        assert row["min_us_each"] <= row["median_us_each"] <= row["max_us_each"]


def test_quickfix_record():
    record = load("06_quickfix")
    summary = record["summary"]
    rows = record["rows"]
    assert record["order"] == ["before", "before_fresh", "after", "worker", "runner"]
    assert summary["layouts"] == 5 and summary["runs_each"] == 5
    assert summary["total_runs"] == 25 and summary["identical_all"] == 5
    assert summary["changed_lines"] == [10]
    assert summary["changed_line"] == 10 and summary["total_lines"] == 19
    assert rows["before"]["returncode"] == 1
    assert rows["before"]["stderr_last"] == ("RuntimeError: There is no current event loop "
                                            "in thread 'MainThread'.")
    assert rows["before"]["stdout"] == "first: pong"
    assert rows["before_fresh"]["returncode"] == 0
    assert rows["before_fresh"]["stdout"] == "second: pong"
    assert summary["before_fresh_warning"] == "DeprecationWarning: There is no current event loop"
    assert rows["after"]["returncode"] == 0
    assert rows["after"]["stdout"] == "first: pong\nsecond: pong"
    assert rows["worker"]["stdout"] == "main: pong\nworker: pong"
    assert rows["runner"]["stdout"] == "first: pong\nsecond: pong\nsame_loop: True"
    assert "get_event_loop" in (ROOT / "sandbox" / "snippet_before.py").read_text()
    assert "asyncio.run(fetch())" in (ROOT / "sandbox" / "snippet_after.py").read_text()


def test_sources_record():
    record = load("07_sources")
    assert record["total"] == 32 and record["verified"] == 32
    assert record["docs_total"] == 20 and record["docs_verified"] == 20
    assert record["source_total"] == 12 and record["source_verified"] == 12
    assert record["docs_314"] == 4 and record["source_314"] == 1
    keys = {quote["key"] for quote in record["quotes"]}
    assert {"events_get_event_loop", "runners_run_guard", "base_check_closed"} <= keys
    assert {"get_event_loop_deprecated", "runner_get_loop", "run_intro"} <= keys
    assert {"py314_whatsnew_removed", "py314_replacing_get_event_loop",
            "py314_policy_note", "py314_get_event_loop_changed",
            "py314_events_get_event_loop"} <= keys


def test_upstream_record():
    record = load("11_upstream")
    assert record["files_identical"] == record["files_total"] == 13
    assert record["quotes_verified_live"] == record["quotes_total"] == 32


def test_module_record():
    record = load("08_module")
    summary = record["summary"]
    assert summary["checks"] == 32 and summary["checks_runs_each"] == 5
    assert summary["total_check_runs"] == 160
    assert summary["checks_ok"] == 32 and summary["checks_identical"] == 32
    assert summary["stress_runs"] == 5 and summary["stress_rounds"] == 50
    assert summary["stress_tasks"] == 200 and summary["stress_coroutines"] == 1000
    assert summary["stress_errors"] == 0
    cells = record["cells"]
    assert cells["run_in_thread_value"]["result"] == "pong thread=loopguard-1"
    assert cells["shutdown_cancels"]["result"] == ("cancelled=1 task_cancelled=True closed=True "
                                                   "after=no_current_loop")
    assert cells["run_sequential_same_loop"]["result"] == "count=3 ids_equal=True"
    assert cells["runner_nested_guard"]["result"].startswith("nested_run Runner.run()")
    assert cells["classify_stopped_early"]["result"] == "stopped_early"
    assert cells["run_in_thread_cancelled"]["result"] == "CancelledError: cancelled in worker"
    assert cells["thread_loop_cancels_pending"]["result"] == (
        "cancelled=True closed=True after=no_current_loop destroyed=0")
    assert cells["shutdown_closed"]["result"] == ("cancelled=0 closed=True "
                                                  "after=no_current_loop")
    assert cells["cancel_pending_off_slot"]["result"] == ("cancelled=1 task_cancelled=True "
                                                          "closed=False")
    assert cells["cancel_pending_running_guard"]["result"] == (
        "RuntimeError: cannot cancel pending tasks on a running loop")


def test_edges_record():
    record = load("09_edges")
    assert record["summary"]["cases"] == 18
    assert record["summary"]["total_runs"] == 90
    assert record["summary"]["identical"] == 18
    cells = record["cells"]
    assert cells["warn_as_error"]["result"] == ("DeprecationWarning: There is no current "
                                                "event loop")
    assert cells["warn_category"]["result"] == "DeprecationWarning exact=True"
    assert cells["already_running"]["result"] == ("RuntimeError: This event loop is already "
                                                  "running")
    assert cells["another_loop_running"]["result"] == ("RuntimeError: Cannot run the event loop "
                                                       "while another loop is running")
    assert cells["close_twice"]["result"] == "closed=True second=ok"
    assert cells["runner_run_after_close"]["result"] == "RuntimeError: Runner is closed"
    assert cells["loop_factory"]["result"] == "loop_factory=pong"
    assert cells["run_non_coroutine"]["result"] == ("ValueError: a coroutine was expected, "
                                                    "got 123")
    assert cells["thread_name_spaces"]["result"] == ("RuntimeError: There is no current event "
                                                     "loop in thread 'a b'.")
    assert cells["main_thread_name"]["result"] == "MainThread main=True daemon=False"
    assert cells["runner_get_loop_lazy"]["result"] == "same=True closed_after=True"


def test_preexisting_record():
    record = load("10_preexisting")
    assert record["total_posts"] == 104
    assert record["new_title_chars"] == 67
    assert record["title_hits"] == []
    assert record["core_mentions"] == []
    assert record["slug_collision"] is False
    assert record["title_collision"] is False


def test_py314_record():
    record = load("12_py314")
    summary = record["summary"]
    assert record["order"] == ["fresh_main", "fresh_run_until", "after_run", "get_then_run",
                               "after_set_none", "closed_current", "inside_coroutine",
                               "worker_thread", "worker_sets_loop", "runner_two_runs",
                               "run_twice", "loop_factory_keeps_slot"]
    assert record["interpreters"]["3.12"]["version"] == "3.12.16"
    assert record["interpreters"]["3.14"]["version"].startswith("3.14.")
    assert summary["cases"] == 12 and summary["runs_each"] == 5
    assert summary["runs_312"] == 60 and summary["runs_314"] == 60
    assert summary["total_runs"] == 120
    assert summary["identical_312"] == 12 and summary["identical_314"] == 12
    assert summary["different_count"] == 4 and summary["same_count"] == 8
    assert summary["different_cases"] == ["fresh_main", "fresh_run_until", "get_then_run",
                                          "worker_sets_loop"]
    assert summary["py312_fresh_warning_count"] == 1
    assert summary["py314_fresh_message"] == "There is no current event loop in thread 'MainThread'."
    assert summary["loop_factory_kept_312"] is True and summary["loop_factory_kept_314"] is True
    cells = record["cells"]
    assert cells["3.12"]["fresh_main"]["outcome"] == "returned"
    assert cells["3.14"]["fresh_main"]["outcome"] == "raised"
    assert cells["3.14"]["fresh_main"]["warning_count"] == 0
    assert cells["3.14"]["fresh_run_until"]["outcome"] == "raised"
    assert cells["3.12"]["fresh_run_until"]["outcome"] == "returned"
    assert cells["3.12"]["worker_sets_loop"]["outcome"] == "returned"
    assert cells["3.14"]["worker_sets_loop"]["outcome"] == "raised"
    for case in ("after_run", "after_set_none", "worker_thread"):
        assert cells["3.12"][case]["outcome"] == "raised"
        assert cells["3.14"][case]["outcome"] == "raised"
    for case in ("closed_current", "inside_coroutine", "runner_two_runs", "run_twice",
                 "loop_factory_keeps_slot"):
        assert cells["3.12"][case]["result"] == cells["3.14"][case]["result"]
    for label in ("3.12", "3.14"):
        for case in record["order"]:
            assert cells[label][case]["identical_runs"] == 5


def test_extras_record():
    record = load("13_extras")
    summary = record["summary"]
    assert record["order"] == ["same_thread", "other_thread"]
    assert summary["cases"] == 2 and summary["runs_each"] == 5 and summary["total_runs"] == 10
    assert summary["identical"] == 2
    assert summary["timeout_ms"] == 300
    assert summary["same_thread_outcome"] == "TimeoutError"
    assert summary["same_thread_done_at_timeout"] is False
    assert 300.0 <= summary["same_thread_ms_median"] < 400.0
    assert summary["other_thread_value"] == "pong"
    assert summary["other_thread_ms_median"] < 50.0
    cells = record["cells"]
    assert cells["same_thread"]["identical_runs"] == 5
    assert cells["other_thread"]["identical_runs"] == 5
    assert cells["same_thread"]["outcome"] == "TimeoutError"
    assert cells["other_thread"]["outcome"] == "returned"
