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
    assert host["sqlite_version"] == "3.46.1"
    assert host["sqlite_module_threadsafety"] == 3
    assert host["sqlite_compile_threadsafe"] == "THREADSAFE=1"
    assert host["fastapi"] == "0.162.7"
    assert host["uvicorn"] == "0.54.0"
    assert host["httpx"] == "0.28.1"
    assert host["aiosqlite"] == "0.22.1"


def test_ops_counts():
    record = load("02_ops")
    summary = record["summary"]
    assert summary["cases"] == 25
    assert summary["runs_each"] == 5
    assert summary["total_runs"] == 125
    assert summary["raised_cells"] == 18
    assert summary["allowed_cells"] == 7
    assert summary["identical_cells"] == 25
    assert summary["message"].startswith("SQLite objects created in a thread")


def test_ops_raised_include_write_and_close():
    cells = load("02_ops")["cells"]
    for op in ("execute", "executemany", "executescript", "cursor", "commit", "rollback",
               "close", "create_function", "backup", "iterdump"):
        outcome = cells[op]["outcome"]
        assert outcome["kind"] == "raised", op
        assert outcome["exc_type"] == "ProgrammingError", op
        assert "created in thread id <created> and this is thread id <this>" in outcome["message"]


def test_ops_allowed_properties_and_interrupt():
    cells = load("02_ops")["cells"]
    assert cells["in_transaction"]["outcome"] == {
        "kind": "allowed", "exc_type": None, "message": None, "value": False}
    assert cells["interrupt"]["outcome"]["value"] == "None"
    assert cells["description"]["outcome"]["value"] == ["id", "name"]
    assert cells["total_changes"]["outcome"]["value"] == 0
    assert cells["isolation_level"]["outcome"]["value"] == ""


def test_shared_counts():
    record = load("03_shared")
    assert record["summary"]["cases"] == 10
    assert record["summary"]["total_runs"] == 50
    assert record["summary"]["identical_cases"] == 10


def test_shared_cross_talk_outcomes():
    cells = load("03_shared")["cells"]
    assert cells["cross_thread_write"]["result"] == {"rows": 3}
    assert cells["commit_commits_other"]["result"] == {
        "rows": 4, "in_transaction_before": True, "in_transaction_after": False}
    assert cells["rollback_undoes_other"]["result"] == {"rows": 2}
    assert cells["begin_nested"]["result"]["result"].startswith(
        "OperationalError: cannot start a transaction within a transaction")
    assert cells["autocommit_rollback"]["result"] == {"rows": 3, "in_transaction": False}
    assert cells["cursor_hijack"]["result"] == {"first": "s0", "second": "X"}
    assert cells["with_block_commit"]["result"] == {"rows": 4}
    assert cells["with_block_raise"]["result"] == {"rows": 4, "raised": True}
    assert cells["locked_two_threads"]["result"] == {"rows": 4}
    assert cells["threadlocal_isolation"]["result"] == {"before_commit": 2, "after_commit": 3}


def test_patterns_summary():
    record = load("04_patterns")
    summary = record["summary"]
    assert summary["layouts"] == 7
    assert summary["runs_each"] == 5
    assert summary["runs_shared_flag"] == 20
    assert summary["total_runs"] == 50
    assert summary["requests_per_run"] == 20
    assert summary["total_requests"] == 1000
    assert summary["layouts_clean"] == 5
    assert summary["unique_error_kinds"] == 8
    assert summary["shared_runs_with_failure"] == 18
    assert summary["shared_runs_zero_failure"] == 2


def test_patterns_module_connection_fails_everywhere():
    cell = load("04_patterns")["cells"]["module_conn"]
    assert cell["sequential"] == [500, 500, 500, 500]
    assert cell["concurrent_200"] == 0 and cell["concurrent_500"] == 16
    assert cell["rows_all"] == [0, 0, 0, 0, 0]


def test_patterns_shared_flag_has_failures():
    record = load("04_patterns")
    cell = record["cells"]["shared_flag"]
    assert cell["runs"] == 20 and len(cell["failures_all"]) == 20
    assert cell["failures_min"] == 0 and cell["failures_max"] == 8
    assert cell["failures_median"] == 3.0
    assert sum(cell["failures_all"]) == 62
    assert cell["rows_all"].count(20) == 17 and cell["rows_all"].count(19) == 3
    assert cell["identical_runs"] == 4
    assert cell["successes_median"] == 13.0
    kinds = {}
    for run in record["runs"]:
        if run["layout"] == "shared_flag":
            for key, value in run["errors"].items():
                name = key.split(" ", 1)[1].split(":", 1)[0]
                kinds[name] = kinds.get(name, 0) + value
    assert kinds == {"TypeError": 53, "OperationalError": 6, "DatabaseError": 1, "IndexError": 1,
                     "SystemError": 1}


def test_patterns_clean_layouts():
    cells = load("04_patterns")["cells"]
    for layout in ("locked", "thread_local", "per_request", "dependency", "aiosqlite"):
        cell = cells[layout]
        assert cell["runs"] == 5, layout
        assert cell["sequential"] == [200, 200, 200, 200], layout
        assert cell["concurrent_200"] == 16 and cell["concurrent_500"] == 0, layout
        assert cell["rows_all"] == [20, 20, 20, 20, 20], layout
    for layout in ("locked", "thread_local", "per_request", "aiosqlite"):
        assert cells[layout]["identical_runs"] == 5, layout
    assert cells["dependency"]["identical_runs"] == 4
    assert cells["dependency"]["same_thread_all"] == [False, True, False, False, False]
    assert cells["per_request"]["connections_all"] == [20] * 5
    assert cells["thread_local"]["connections_all"] == [8, 8, 8, 8, 7]
    assert cells["aiosqlite"]["connections_all"] == [1] * 5
    assert cells["aiosqlite"]["worker_threads_all"] == [1] * 5
    assert cells["aiosqlite"]["connection_on_handler_thread_all"] == [False] * 5


def test_write_contention_summary():
    record = load("12_busy")
    summary = record["summary"]
    assert summary["cases"] == 3 and summary["reps"] == 5
    assert summary["calls"] == 1000 and summary["threads"] == 4
    assert summary["total_calls"] == 15000
    cells = record["cells"]
    assert cells["per_request_default"]["locked_all"] == [0, 0, 0, 0, 0]
    assert cells["per_request_default"]["rows_all"] == [1000] * 5
    assert cells["per_request_default"]["identical_runs"] == 5
    assert cells["per_request_50ms"]["locked_all"] == [1, 0, 0, 0, 1]
    assert cells["per_request_50ms"]["locked_total"] == 2
    zero = cells["per_request_timeout0"]
    assert zero["locked_all"] == [696, 733, 695, 690, 705]
    assert zero["locked_min"] == 690 and zero["locked_max"] == 733
    assert zero["locked_median"] == 696 and zero["locked_pct_median"] == 69.6
    assert zero["locked_total"] == 3519
    assert sum(zero["locked_by_stage_all"]["insert"]) == 2671
    assert sum(zero["locked_by_stage_all"]["commit"]) == 830
    assert sum(zero["locked_by_stage_all"]["select"]) == 18
    assert cells["per_request_default"]["journal_mode"] == "delete"


def test_cost_summary_and_ordering():
    record = load("05_cost")
    assert record["summary"]["layouts"] == 6
    assert record["summary"]["reps"] == 5
    assert record["summary"]["total_calls"] == 30000
    rows = record["rows"]
    assert rows["single_shared"]["median_ms"] < rows["connect_per_call_1"]["median_ms"]
    assert rows["shared_locked_4"]["median_ms"] < rows["connect_per_call_4"]["median_ms"]
    assert rows["thread_local_4"]["median_ms"] < rows["connect_per_call_4"]["median_ms"]
    assert rows["connect_per_call_1"]["connections"] == 1000
    assert rows["thread_local_4"]["connections"] == 4
    for row in rows.values():
        assert row["rows_all"] == [1000] * 5


def test_quickfix_summary():
    summary = load("06_quickfix")["summary"]
    assert summary["layouts"] == 5 and summary["runs_each"] == 5
    assert summary["before_rc"] == 1 and summary["after_rc"] == 0
    assert summary["changed_line"] == 14
    assert summary["total_lines"] == 32
    assert summary["before_error"] == ("ProgrammingError: SQLite objects created in a thread "
                                       "can only be used in that same thread")
    assert summary["after_stdout"] == "rows=2 thread=worker-1"
    assert summary["locked_stdout"] == "rows=4"
    assert summary["thread_local_stdout"] == "rows=4"
    assert summary["trap_rc"] == 0 and summary["trap_stdout"] == "rows=2"
    assert summary["identical_all"] == 5


def test_sources_and_upstream():
    sources = load("07_sources")
    assert sources["total"] == 24 and sources["verified"] == 24
    assert sources["docs_total"] == 16 and sources["source_total"] == 8
    upstream = load("11_upstream")
    assert upstream["files_total"] == 8 and upstream["files_identical"] == 8
    assert upstream["quotes_total"] == 24 and upstream["quotes_verified_live"] == 24


def test_module_summary():
    record = load("08_module")
    summary = record["summary"]
    assert summary["checks"] == 58
    assert summary["total_check_runs"] == 290
    assert summary["checks_ok"] == 58
    assert summary["checks_identical"] == 58
    assert summary["stress_errors"] == 0
    assert summary["stress_total_calls"] == 60000
    assert summary["stress_rows_all"] == [12000] * 5
    cells = record["cells"]
    for name in ("locked_nested_outer_rollback", "threadlocal_nested_outer_rollback",
                 "locked_run_inside_transaction_rolls_back",
                 "threadlocal_run_inside_transaction_rolls_back",
                 "locked_nested_inner_rollback", "threadlocal_nested_inner_rollback",
                 "classify_transaction_state_commit", "classify_transaction_state_begin",
                 "classify_transaction_state_database_error",
                 "locked_commit_failure_rolls_back", "threadlocal_commit_failure_rolls_back",
                 "locked_rejects_autocommit_true", "threadlocal_rejects_autocommit_true",
                 "autocommit_true_rollback_noop", "locked_inner_conflict_keeps_original_error",
                 "threadlocal_inner_conflict_keeps_original_error"):
        assert cells[name]["ok"] is True, name
        assert cells[name]["identical_runs"] == 5, name
    assert cells["threadlocal_releases_dead_threads"]["result"].startswith(
        "opened=200 alive=0 closed=0 fds=")
    assert cells["threadlocal_releases_dead_threads"]["identical_runs"] == 5


def test_autocommit_summary():
    record = load("13_autocommit")
    summary = record["summary"]
    assert summary["cases"] == 6 and summary["runs_each"] == 5
    assert summary["total_runs"] == 30 and summary["total_inserts"] == 42000
    assert summary["errors_cached_128"] == 23
    assert summary["runs_with_errors_cached_128"] == 11
    assert summary["lost_cached_128"] == 6 and summary["dup_cached_128"] == 6
    assert summary["runs_with_loss_cached_128"] == 5
    assert summary["errors_cached_0"] == 0 and summary["lost_cached_0"] == 0
    assert summary["dup_cached_0"] == 0 and summary["clean_runs_cached_0"] == 15
    cells = record["cells"]
    assert cells["t2_c128"]["errors_all"] == [2, 0, 0, 1, 0]
    assert cells["t4_c128"]["errors_all"] == [4, 1, 1, 1, 2]
    assert cells["t8_c128"]["errors_all"] == [5, 1, 1, 4, 0]
    assert cells["t2_c128"]["lost_all"] == [1, 2, 0, 0, 1]
    assert cells["t8_c128"]["lost_all"] == [1, 0, 0, 0, 1]
    assert cells["t2_c128"]["cached_statements"] == 128
    assert cells["t4_c128"]["cached_statements"] == 128
    assert cells["t8_c128"]["cached_statements"] == 128
    for name in ("t2_c0", "t4_c0", "t8_c0"):
        assert cells[name]["errors_total"] == 0 and cells[name]["lost_total"] == 0
        assert cells[name]["dup_total"] == 0 and cells[name]["identical_runs"] == 5
    for name in ("t2_c128", "t4_c128", "t8_c128"):
        assert set(cells[name]["kinds"]) == {
            "InterfaceError: bad parameter or other API misuse"}
        assert cells[name]["lost_total"] == cells[name]["dup_total"]


def test_fastapi_dependency_record():
    record = load("14_fastapi_dep")
    assert record["empty_dir_before"] is True
    assert record["db_created_on_import"] is True
    assert record["post_statuses"] == [200, 200]
    assert record["get_status"] == 200
    assert record["get_rows"] == [[1, "alpha"], [2, "beta"]]
    assert record["ok"] is True


def test_edges_summary():
    record = load("09_edges")
    assert record["summary"]["cases"] == 18
    assert record["summary"]["total_runs"] == 90
    assert record["summary"]["identical"] == 18
    cells = record["cells"]
    assert cells["interrupt_other_thread"]["result"] == "allowed: None"
    assert cells["with_enter_main_exit_worker"]["result"] == "ProgrammingError: thread_affinity"
    assert cells["execute_after_close"]["result"] == "ProgrammingError: closed_object"


def test_preexisting_clean():
    record = load("10_preexisting")
    assert record["total_posts"] == 106
    assert record["title_hits"] == []
    assert record["core_mentions"] == []
    assert record["slug_collision"] is False
    assert record["title_collision"] is False
    assert 60 <= record["new_title_chars"] <= 72
