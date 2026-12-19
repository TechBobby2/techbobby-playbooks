"""The recorded JSON files: every probe's numbers read back and checked against each other."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RESULTS = HERE / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


HOST = load("01_host.json")
TIMEOUT = load("02_timeout.json")
HEARTBEAT = load("03_heartbeat.json")
SIGNALS = load("04_signals.json")
EXTRA = load("05_extra.json")
SOURCES = load("06_sources.json")
CADENCE = load("07_uvicorn_cadence.json")
GTHREAD = load("08_gthread_limits.json")
CELLS = TIMEOUT["cells"]
HB = HEARTBEAT["cells"]
SIG = SIGNALS["cells"]
EX = EXTRA["cells"]
CAD = CADENCE["cells"]
GC = GTHREAD["cells"]
RUNS = TIMEOUT["runs_each"]


def median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


# ------------------------------------------------------------------ host
def test_host_records_the_versions_and_defaults():
    assert HOST["gunicorn"] == "27.0.1"
    assert HOST["uvicorn"] == "0.54.0"
    assert HOST["python"] == "3.12.16"
    assert HOST["defaults"]["timeout"] == 30
    assert HOST["defaults"]["graceful_timeout"] == 30
    assert HOST["defaults"]["keepalive"] == 2
    assert HOST["defaults"]["worker_class"] == "sync"
    assert HOST["defaults"]["preload_app"] is False


def test_host_clocks_put_the_wall_clock_far_ahead_of_monotonic():
    assert HOST["clocks"]["wall_minus_monotonic_s"] == 1797670296
    assert HOST["clocks"]["wall_epoch_s"] > 1_700_000_000
    assert 0 < HOST["clocks"]["monotonic_s"] < 1_000_000


# ------------------------------------------------------------------ every cell has its runs
def test_the_original_probes_ran_five_runs_per_cell():
    assert RUNS == 5
    for cells in (CELLS, HB, SIG, EX):
        for name, cell in cells.items():
            assert len(cell["runs"]) == 5, name
            assert cell["summary"]["runs"] == 5, name
    assert len(CELLS) + len(HB) + len(SIG) + len(EX) == 24


def test_the_follow_up_probes_have_their_own_run_counts_and_28_cells_in_all():
    assert len(CAD["uvicorn_async_t1_30"]["runs"]) == 30
    assert len(CAD["uvicorn_async_t2_10"]["runs"]) == 10
    assert CADENCE["runs_each"] == {"uvicorn_async_t1_30": 30, "uvicorn_async_t2_10": 10}
    assert len(GC) == 2
    for name, cell in GC.items():
        assert len(cell["runs"]) == 5, name
    total_cells = 24 + len(CAD) + len(GC)
    assert total_cells == 28
    total_runs = sum(len(cell["runs"]) for cells in (CELLS, HB, SIG, EX, CAD, GC)
                     for cell in cells.values())
    assert total_runs == 170


# ------------------------------------------------------------------ 02 timeout matrix
def test_requests_inside_the_timeout_are_never_killed():
    for name in ("ok_t1_200", "under_t1_900"):
        cell = CELLS[name]
        assert cell["summary"]["statuses"] == ["200"]
        assert cell["summary"]["timeout_runs"] == 0
        assert all(run["timeout_ms"] is None for run in cell["runs"])


def test_timeout_zero_disables_the_arbiter_check():
    cell = CELLS["zero_t0_2500"]
    assert cell["summary"]["statuses"] == ["200"]
    assert cell["summary"]["timeout_runs"] == 0
    assert all(run["elapsed_ms"] >= 2500 for run in cell["runs"])


def test_requests_over_the_timeout_get_500_from_the_sync_worker():
    for name in ("over_t1_3000", "over_t2_5000", "over_t3_6000"):
        cell = CELLS[name]
        assert cell["summary"]["timeout_runs"] == 5, name
        assert cell["summary"]["statuses"] == ["500"], name
        assert all(run["error"] is None for run in cell["runs"])


def test_the_timeout_lands_between_the_setting_and_one_tick_later():
    for name, setting in (("over_t1_3000", 1000), ("over_t2_5000", 2000),
                          ("over_t3_6000", 3000)):
        summary = CELLS[name]["summary"]
        assert setting <= summary["timeout_ms"]["min"]
        assert summary["timeout_ms"]["max"] <= setting + 1000
        for run, overhead in zip(CELLS[name]["runs"], summary["overhead_ms"]["values"]):
            assert abs(overhead - round(run["timeout_ms"] - setting, 1)) < 0.15


def test_the_detection_overhead_spreads_across_the_tick():
    summary = CELLS["over_t1_3000"]["summary"]["overhead_ms"]
    assert summary["max"] - summary["min"] > 500
    assert summary["max"] < 1000


def test_a_request_ten_percent_over_timeout_survives_four_of_five_phases():
    cell = CELLS["over_t1_1100"]
    statuses = [run["status"] for run in cell["runs"]]
    assert statuses.count(200) == 4 and statuses.count(500) == 1
    killed = next(run for run in cell["runs"] if run["timeout_ms"] is not None)
    assert killed["timeout_ms"] < 1100


def test_a_new_worker_boots_within_a_few_dozen_milliseconds():
    for name in ("over_t1_3000", "over_t2_5000", "over_t3_6000"):
        gaps = CELLS[name]["summary"]["respawn_gap_ms"]
        assert 5 <= gaps["min"] <= gaps["max"] <= 100
    gaps = CELLS["over_t1_3000"]["summary"]["respawn_gap_ms"]["values"]
    assert abs(median(gaps) - CELLS["over_t1_3000"]["summary"]["respawn_gap_ms"]["median"]) < 0.05


# ------------------------------------------------------------------ 03 heartbeat
def test_idle_heartbeat_period_is_half_the_timeout():
    one = HB["idle_sync_t1"]["summary"]
    two = HB["idle_sync_t2"]["summary"]
    assert 480 <= one["interval_median_ms"]["median"] <= 520
    assert 960 <= two["interval_median_ms"]["median"] <= 1040
    assert abs(two["interval_median_ms"]["median"] / one["interval_median_ms"]["median"] - 2) < 0.05


def test_a_busy_sync_worker_never_touches_the_heartbeat():
    cell = HB["busy_sync_t1"]
    assert cell["summary"]["notify_count_while_busy"]["max"] == 0
    assert cell["summary"]["statuses"] == ["500"]
    for run in cell["runs"]:
        assert run["accept_notify_rel_ms"] is not None
        assert abs(run["accept_notify_rel_ms"]) < 50
        assert abs(run["stale_at_timeout_ms"] - (run["timeout_ms"] - run["accept_notify_rel_ms"])) < 2.0


def test_the_gthread_worker_notifies_twice_through_the_same_request():
    cell = HB["busy_gthread_t1"]
    assert cell["summary"]["statuses"] == ["200"]
    assert cell["summary"]["notify_count_while_busy"]["min"] == 2
    assert 990 <= cell["summary"]["interval_median_ms"]["median"] <= 1010


def test_uvicorn_heartbeat_cadence_is_one_second_not_half_the_timeout():
    cell = HB["busy_uvicorn_async_t1"]
    interval = cell["summary"]["interval_median_ms"]
    assert 990 <= interval["median"] <= 1010
    killed = [run for run in cell["runs"] if run["timeout_ms"] is not None]
    assert 1 <= len(killed) <= 4
    for run in killed:
        assert run["error"] == "RemoteDisconnected"
        assert 1000 <= run["stale_at_timeout_ms"] <= 1010


# ------------------------------------------------------------------ 04 signals
def test_the_stock_sync_worker_leaves_no_signal_line():
    cell = SIG["sig_default"]
    assert cell["summary"]["statuses"] == ["500"]
    assert cell["summary"]["sigkill_lines"] == []
    assert cell["summary"]["code_lines"] == []
    assert all(run["sigkill_line_ms"] is None for run in cell["runs"])
    assert all(run["error_line_ms"] is not None for run in cell["runs"])


def test_ignored_sigabrt_is_followed_by_sigkill_one_tick_later():
    cell = SIG["sig_ignore"]
    assert cell["summary"]["errors"] == ["RemoteDisconnected"]
    assert cell["summary"]["timeout_runs"] == 5
    gaps = cell["summary"]["reap_gap_ms"]
    assert 990 <= gaps["min"] <= gaps["max"] <= 1010
    assert all("Perhaps out of memory?" in line for line in cell["summary"]["sigkill_lines"])
    assert all(19000 < run["rss_kb"] < 21000 for run in cell["runs"])


def test_the_abort_signal_is_sigabrt_and_a_handler_chooses_the_exit_code():
    cell = SIG["sig_catch"]
    assert cell["summary"]["abort_signum"] == [6]
    assert len(cell["summary"]["code_lines"]) == 5
    assert all("exited with code 42." in line for line in cell["summary"]["code_lines"])
    for run in cell["runs"]:
        assert run["abort_pid_matches"] is True
        assert abs(run["abort_handler_ms"] - run["timeout_ms"]) < 3.0
        assert run["reap_gap_ms"] < 5


# ------------------------------------------------------------------ 05 extra
def test_client_gets_a_full_500_page_when_headers_were_not_sent():
    cell = EX["client_timeout_500"]
    assert [run["bytes"] for run in cell["runs"]] == [244] * 5
    assert all(run["status_line"] == "HTTP/1.1 500 Internal Server Error" for run in cell["runs"])
    assert all(run["ending"] == "eof" for run in cell["runs"])


def test_a_response_already_started_is_cut_short():
    cell = EX["client_partial_200"]
    assert [run["bytes"] for run in cell["runs"]] == [151] * 5
    assert all(run["status_line"] == "HTTP/1.1 200 OK" for run in cell["runs"])
    assert all(run["ending"] == "eof" for run in cell["runs"])


def test_gthread_and_uvicorn_async_workers_survive_the_same_request():
    for name in ("gthread_sleep", "uvicorn_async_t2"):
        cell = EX[name]
        assert cell["summary"]["statuses"] == ["200"], name
        assert all(run["timeout_ms"] is None for run in cell["runs"]), name
        assert all(2990 <= run["elapsed_ms"] <= 3020 for run in cell["runs"]), name


def test_uvicorn_blocking_call_is_killed_and_dies_by_sigabrt():
    cell = EX["uvicorn_block_t2"]
    assert cell["summary"]["statuses"] == ["None"]
    assert cell["summary"]["errors"] == ["RemoteDisconnected"]
    assert all(run["timeout_ms"] is not None for run in cell["runs"])
    assert all(run["timeout_ms"] < 2000 for run in cell["runs"])
    for run in cell["runs"]:
        assert 0 <= run["sigabrt_line_ms"] - run["timeout_ms"] < 5


def test_slow_boot_is_not_killed_by_the_timer():
    cell = EX["boot_slow_t1"]
    assert cell["summary"]["statuses"] == ["200"]
    assert cell["summary"]["timeout_lines"]["max"] == 0
    assert all(2500 <= run["ready_ms"] <= 2700 for run in cell["runs"])
    for run in cell["runs"]:
        assert isinstance(run["pre_notify_age_s"], float)
        assert 1_700_000_000 < run["pre_notify_age_s"] < 1_900_000_000


def test_preload_moves_the_import_into_the_master():
    cell = EX["boot_preload_t1"]
    assert cell["summary"]["timeout_lines"]["max"] == 0
    assert all(run["start_line_ms"] > 2500 for run in cell["runs"])
    assert all(2500 <= run["ready_ms"] <= 2800 for run in cell["runs"])


def test_an_import_error_is_worker_failed_to_boot_and_exit_code_3():
    cell = EX["boot_crash"]
    assert [run["master_exit_code"] for run in cell["runs"]] == [3] * 5
    assert all(100 <= run["exit_after_ms"] <= 300 for run in cell["runs"])
    lines = [entry["line"] for entry in cell["runs"][0]["lines"]]
    assert any("exited with code 3." in line for line in lines)
    assert any("Reason: Worker failed to boot." in line for line in lines)


def test_graceful_shutdown_sigkills_the_request_at_the_graceful_timeout():
    cell = EX["graceful_shutdown"]
    assert cell["summary"]["master_exit_code"]["median"] == 0
    for run in cell["runs"]:
        assert 995 <= run["client_after_sigterm_ms"] <= 1015
        assert 995 <= run["shutdown_line_ms"] <= 1015
        assert run["sigkill_line_ms"] is None
        assert run["worker_state_after"] == "Z"


# ------------------------------------------------------------------ 07 uvicorn cadence at scale
def test_uvicorn_timeout_one_30_runs_kills_a_minority_with_a_stale_stamp():
    cell = CAD["uvicorn_async_t1_30"]
    summary = cell["summary"]
    assert summary["runs"] == 30
    killed = [run for run in cell["runs"] if run["killed"]]
    assert summary["killed"] == len(killed)
    assert 1 <= len(killed) <= 10
    assert summary["survived"] + summary["killed"] == 30
    assert sorted(summary["statuses"]) == ["200", "None"]
    assert summary["errors"] == ["None", "RemoteDisconnected"]
    for run in killed:
        assert run["error"] == "RemoteDisconnected"
        assert 1000 < run["stale_at_timeout_ms"] <= 1010
    for run in cell["runs"]:
        if not run["killed"]:
            assert run["status"] == 200 and 2990 <= run["elapsed_ms"] <= 3030
    staggers = [run["stagger_s"] for run in cell["runs"]]
    assert len([value for value in staggers if value == 0.0]) == 3


def test_uvicorn_timeout_two_control_10_runs_all_answer_200():
    cell = CAD["uvicorn_async_t2_10"]
    assert cell["summary"]["runs"] == 10
    assert cell["summary"]["killed"] == 0
    assert cell["summary"]["statuses"] == ["200"]
    assert all(run["timeout_ms"] is None for run in cell["runs"])
    assert all(2990 <= run["elapsed_ms"] <= 3020 for run in cell["runs"])


# ------------------------------------------------------------------ 08 gthread limits
def test_gthread_c_call_holding_the_gil_stops_the_heartbeat_and_ends_in_sigkill():
    cell = GC["gthread_c_block_t1"]
    summary = cell["summary"]
    assert summary["runs"] == 5
    assert summary["statuses"] == ["None"]
    assert summary["errors"] == ["RemoteDisconnected"]
    assert summary["timeout_ms"]["n"] == 5
    assert summary["sigabrt_lines"] == 0
    assert summary["sigkill_lines"] == 5
    assert summary["worker_exiting_lines"] == 0
    assert summary["notify_count_while_busy"]["max"] == 0
    assert 990 <= summary["sigkill_gaps_ms"]["min"] <= summary["sigkill_gaps_ms"]["max"] <= 1010
    for run in cell["runs"]:
        assert 1000 < run["stale_at_timeout_ms"] < run["timeout_ms"]
        assert 1700 <= run["timeout_ms"] <= 2000
        assert run["sigabrt_line_ms"] is None
        assert run["sigkill_line_ms"] is not None
    calibration = GTHREAD["c_call_ms"]
    assert calibration["n"] == 3 and 3000 <= calibration["min"] <= calibration["max"] <= 5000


def test_gthread_full_thread_pool_queues_a_request_without_a_timeout():
    cell = GC["gthread_pool_saturation_t1"]
    summary = cell["summary"]
    assert summary["runs"] == 5
    assert summary["queued_statuses"] == ["200"]
    assert summary["slow_statuses"] == ["200"]
    assert 2500 <= summary["queued_elapsed_ms"]["min"] <= summary["queued_elapsed_ms"]["max"] <= 2900
    assert summary["timeout_lines_max"] == 0
    assert summary["respawn_lines_max"] == 0
    assert summary["worker_unchanged"] == 5
    for run in cell["runs"]:
        assert run["timeout_lines"] == 0 and run["respawn_lines"] == 0
        assert run["pid_before"] == run["pid_after"]


# ------------------------------------------------------------------ 06 sources
def test_every_quotation_was_found_in_its_source():
    assert SOURCES["total"] == 57
    assert SOURCES["verified"] == SOURCES["total"]
    assert SOURCES["missing"] == []
    assert len({quote["key"] for quote in SOURCES["quotes"]}) == SOURCES["total"]
    for quote in SOURCES["quotes"]:
        assert quote["found"], quote["key"]
        if quote["kind"] == "src":
            assert quote["line"] and quote["line"] > 0, quote["key"]
