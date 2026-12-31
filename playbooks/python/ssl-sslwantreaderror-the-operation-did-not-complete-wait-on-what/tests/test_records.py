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
    assert host["openssl"].startswith("OpenSSL 3.5.10")
    assert host["has_tls13"] is True
    assert host["default_selector"] == "EpollSelector"
    assert host["cpus"] == 4
    assert host["rlimit_nofile_soft"] == 1024
    assert host["rlimit_nofile_hard"] == 4096


def test_experiment_a_counts():
    record = load("02_handshake")
    summary = record["summary"]
    assert record["order"] == ["tls13", "tls12", "blocking_tls13", "blocking_tls12"]
    assert summary["cases"] == 4 and summary["runs_each"] == 5
    assert summary["total_runs"] == 20
    assert summary["identical_cells"] == 4
    assert summary["tls13_client_want_read"] == 1
    assert summary["tls13_server_want_read"] == 2
    assert summary["tls12_client_want_read"] == 2
    assert summary["tls12_server_want_read"] == 2
    assert summary["tls13_client_want_write"] == 0
    assert summary["tls12_server_want_write"] == 0
    assert summary["blocking_want_read_total"] == 0


def test_experiment_a_steps():
    cells = load("02_handshake")["cells"]
    assert cells["tls13"]["client"]["steps"] == ["want_read", "done"]
    assert cells["tls13"]["server"]["steps"] == ["want_read", "want_read", "done"]
    assert cells["tls12"]["client"]["steps"] == ["want_read", "want_read", "done"]
    assert cells["tls12"]["server"]["steps"] == ["want_read", "want_read", "done"]
    assert cells["blocking_tls13"]["client"]["steps"] == ["done"]
    assert cells["tls13"]["client"]["version"] == "TLSv1.3"
    assert cells["tls13"]["client"]["cipher"] == "TLS_AES_256_GCM_SHA384"
    assert cells["tls12"]["client"]["version"] == "TLSv1.2"
    assert cells["tls12"]["client"]["cipher"] == "ECDHE-ECDSA-AES256-GCM-SHA384"


def test_experiment_b_counts():
    record = load("03_io")
    summary = record["summary"]
    assert len(record["order"]) == 8
    assert summary["total_runs"] == 40
    assert summary["identical_cells"] == 8
    assert summary["raised_cases"] == 6
    assert summary["want_read_cases"] == 3
    assert summary["want_write_cases"] == 1
    assert summary["timeout_cases"] == 1
    assert summary["eof_raised_cases"] == 1
    assert summary["returned_cases"] == 2
    assert summary["eof_cases"] == 2


def test_experiment_b_cells():
    cells = load("03_io")["cells"]
    want = "The operation did not complete (read) (_ssl.c:2581)"
    assert cells["recv_no_data"]["raised"] == "SSLWantReadError"
    assert cells["recv_no_data"]["errno"] == 2
    assert cells["recv_no_data"]["message"] == want
    assert cells["recv_timeout_zero"]["message"] == want
    assert cells["recv_timeout_50ms"]["raised"] == "TimeoutError"
    assert cells["recv_timeout_50ms"]["message"] == "The read operation timed out"
    assert cells["send_fill"]["raised"] == "SSLWantWriteError"
    assert cells["send_fill"]["errno"] == 3
    assert cells["send_fill"]["message"] == (
        "The operation did not complete (write) (_ssl.c:2428)")
    assert cells["send_fill"]["bytes_sent_median"] == 2621440
    assert cells["send_fill"]["calls_median"] == 160
    assert cells["recv_close_notify"]["eof"] is True
    assert cells["recv_abrupt_eof"]["eof"] is True
    assert cells["recv_abrupt_eof"]["raised"] is None
    assert cells["recv_abrupt_eof_strict"]["raised"] == "SSLEOFError"
    assert cells["recv_abrupt_eof_strict"]["errno"] == 8
    assert cells["unwrap_no_close_notify"]["first"]["message"] == (
        "The operation did not complete (read) (_ssl.c:2707)")
    assert cells["unwrap_no_close_notify"]["after_close_notify"]["returned"] == "SSLSocket"


def test_experiment_c():
    record = load("04_pending")
    summary = record["summary"]
    cells = record["cells"]
    assert summary["total_runs"] == 25
    assert summary["identical_cells"] == 5
    assert summary["single_record_select_ready"] == 0
    assert summary["two_record_select_ready"] is True
    assert cells["rec_100"]["pending_after_first"] == 99
    assert cells["rec_400"]["pending_after_first"] == 399
    assert cells["rec_1000"]["pending_after_first"] == 999
    assert cells["rec_100"]["select_ready_now"] is False
    assert cells["rec_100x2"]["select_ready_now"] is True
    assert cells["rec_100x2"]["rest_bytes"] == 199
    assert cells["rec_100"]["next_recv_sizes"] == [99]
    assert cells["rec_400"]["next_recv_sizes"] == [399]
    assert cells["rec_1000"]["next_recv_sizes"] == [999]
    assert cells["rec_100x2"]["next_recv_sizes"] == [99, 100]
    assert cells["rec_100x2"]["next_recv_calls"] == 2
    assert summary["two_record_next_first"] == 99
    assert summary["two_record_next_second"] == 100
    assert summary["two_record_next_calls"] == 2
    assert summary["single_next_calls"] == 1
    assert cells["wrong_wait"]["read_ready"] is False
    assert cells["wrong_wait"]["write_ready"] is True
    assert cells["wrong_wait"]["resumed_bytes"] == 16384


def test_experiment_d():
    record = load("05_cost")
    rows = record["rows"]
    assert record["summary"]["total_runs"] == 25
    assert rows["want_read"]["calls"] == 100000
    assert rows["want_read"]["exceptions"] == 100000
    assert rows["want_read"]["median_ms"] == 187.963
    assert rows["want_read"]["median_us_each"] == 1.88
    assert rows["select_select"]["median_us_each"] == 0.767
    assert rows["PollSelector"]["median_us_each"] == 0.576
    assert rows["EpollSelector"]["median_us_each"] == 0.64
    assert rows["SelectSelector"]["median_us_each"] == 1.275


def test_session_ticket():
    record = load("13_session_ticket")
    summary = record["summary"]
    assert record["order"] == ["tls13", "tls13_no_tickets", "tls12"]
    assert summary["cases"] == 3 and summary["runs_each"] == 5
    assert summary["total_runs"] == 15
    assert summary["identical"] == 3 and summary["ok_runs"] == 3
    assert summary["tls13_ticket_events"] == 2 and summary["tls13_readable_now"] is True
    assert summary["tls13_server_num_tickets"] == 2
    assert summary["tls13_no_tickets_ticket_events"] == 0
    assert summary["tls13_no_tickets_server_num_tickets"] == 0
    assert summary["tls12_ticket_events"] == 0 and summary["tls12_readable_now"] is False
    cells = record["cells"]
    assert cells["tls13"]["events"] == ["want_read", "want_read"]
    assert cells["tls13"]["direct_recv"] == "SSLWantReadError"
    assert cells["tls13"]["app_data_ok"] is True
    assert cells["tls13_no_tickets"]["events"] == []
    assert cells["tls12"]["events"] == []


def test_retry_content():
    record = load("14_retry_content")
    summary = record["summary"]
    assert record["order"] == ["short_buffer", "same_length_new", "longer_buffer", "same_exact"]
    assert summary["cases"] == 4 and summary["runs_each"] == 5
    assert summary["total_runs"] == 20 and summary["identical"] == 4
    assert summary["fill_bytes"] == 2621440 and summary["fill_calls"] == 160
    assert summary["short_raised"] == "SSLError" and summary["short_errno"] == 1
    assert "BAD_LENGTH" in summary["short_message"] and summary["short_tail_bytes"] == 0
    assert summary["same_length_return"] == 16384
    assert summary["same_length_old"] == 16384 and summary["same_length_new"] == 0
    assert summary["longer_return"] == 24576
    assert summary["longer_old"] == 16384 and summary["longer_new"] == 8192
    assert summary["longer_head_on_wire"] == 0
    assert summary["exact_return"] == 16384 and summary["exact_old"] == 16384
    cells = record["cells"]
    assert cells["longer_buffer"]["new_tail_on_wire"] == 8192


def test_wait_cost():
    record = load("15_wait_cost")
    summary = record["summary"]
    assert record["order"] == ["busy_recv", "select_select", "PollSelector"]
    assert summary["methods"] == 3 and summary["reps"] == 5
    assert summary["total_runs"] == 15 and summary["wait_ms"] == 500
    assert 400 < summary["busy_recv_cpu_ms_median"] <= 500
    assert 0 < summary["select_select_cpu_ms_median"] < 1
    assert 0 < summary["poll_cpu_ms_median"] < 1
    assert summary["all_readable_false"] is True
    rows = record["rows"]
    assert rows["busy_recv"]["exceptions_median"] == rows["busy_recv"]["calls_median"]
    assert rows["busy_recv"]["calls_median"] > 100000
    assert rows["select_select"]["calls_median"] == 1
    assert rows["PollSelector"]["calls_median"] == 1
    assert rows["busy_recv"]["readable_any"] is False


def test_quickfix():
    record = load("06_quickfix")
    summary = record["summary"]
    assert summary["changed_line"] == 52 and summary["total_lines"] == 57
    assert summary["before_rc"] == 1 and summary["before_identical"] == 5
    assert summary["after_rc"] == 0 and summary["after_identical"] == 5
    assert summary["before_ready_rc"] == 0
    assert summary["select_rc"] == 0 and summary["poll_rc"] == 0
    assert summary["before_error"] == (
        "ssl.SSLWantReadError: The operation did not complete (read) (_ssl.c:2581)")
    assert summary["after_stdout"] == "reply: pong:hello"
    assert summary["identical_all"] == 5


def test_sources():
    record = load("07_sources")
    assert record["total"] == 25 and record["verified"] == 25
    assert record["docs_total"] == 17 and record["source_total"] == 8
    assert all(quote["verified"] for quote in record["quotes"])


def test_module():
    record = load("08_module")
    summary = record["summary"]
    assert summary["checks"] == 26
    assert summary["checks_ok"] == 26
    assert summary["checks_identical"] == 26
    assert summary["total_check_runs"] == 130
    assert summary["stress_errors"] == 0
    assert summary["stress_bytes"] == 102400
    assert all(run["echoed"] == 102400 for run in record["stress_runs"])


def test_edges():
    record = load("09_edges")
    assert record["summary"]["cases"] == 20
    assert record["summary"]["total_runs"] == 100
    assert record["summary"]["identical"] == 20
    cells = record["cells"]
    assert cells["handshake_message"]["result"].endswith("(_ssl.c:1011)")
    assert cells["recv_message"]["result"].endswith("(_ssl.c:2581)")
    assert cells["send_message"]["result"].endswith("(_ssl.c:2428)")
    assert cells["unwrap_message"]["result"].endswith("(_ssl.c:2707)")
    assert "BAD_LENGTH" in cells["different_length_retry"]["result"]
    assert "UNEXPECTED_EOF_WHILE_READING" in cells["ragged_eof_strict"]["result"]
    assert cells["wrap_true_nonblocking"]["result"].startswith("ValueError:")
    assert cells["write_timeout_50ms"]["result"] == "TimeoutError: The write operation timed out"
    assert cells["handshake_timeout_50ms"]["result"].endswith("The handshake operation timed out")


def test_partial_record():
    record = load("12_partial_record")
    summary = record["summary"]
    assert summary["total_runs"] == 5 and summary["identical"] == 5
    assert summary["ok_runs"] == 5
    assert summary["record_bytes"] == 129 and summary["held_bytes"] == 5
    assert summary["rest_bytes"] == 124 and summary["payload"] == 100
    assert summary["select_ready"] is True
    assert summary["first"] == "SSLWantReadError"
    assert summary["after_bytes"] == 100
    assert summary["result"] == ("ready=True held=5 of 129 first=SSLWantReadError after=100")


def test_upstream():
    record = load("11_upstream")
    assert record["files_total"] == 5 and record["files_identical"] == 5
    assert record["quotes_total"] == 25 and record["quotes_verified_live"] == 25
    assert record["message_lines_ok"] is True


def test_send_timeout():
    record = load("16_send_timeout")
    summary = record["summary"]
    assert record["order"] == ["full_length", "pending_length"]
    assert summary["cases"] == 2 and summary["runs_each"] == 5
    assert summary["total_runs"] == 10 and summary["identical"] == 2
    assert summary["capacity_bytes"] == 2621440 and summary["fill_calls"] == 160
    assert summary["payload_bytes"] == 2637824 and summary["timeout_ms"] == 100
    assert summary["raised"] == "TimeoutError"
    assert summary["before_retry_bytes"] == 2621440 and summary["pending_bytes"] == 16384
    assert summary["full_length"] == 2637824 and summary["full_return"] == 2637824
    assert summary["full_old_q"] == 16384 and summary["full_new_r"] == 0
    assert summary["pending_length"] == 16384 and summary["pending_raised"] == "SSLError"
    assert "BAD_LENGTH" in summary["pending_message"]
    assert summary["pending_old_q"] == 0 and summary["pending_new_r"] == 0
    cells = record["cells"]
    assert cells["full_length"]["identical_runs"] == 5
    assert cells["pending_length"]["identical_runs"] == 5


def test_recv_wait_timeout():
    record = load("17_recv_wait_timeout")
    summary = record["summary"]
    assert record["order"] == ["deadline", "reset"]
    assert summary["cases"] == 2 and summary["runs_each"] == 5
    assert summary["total_runs"] == 10 and summary["identical"] == 2
    assert summary["ok_runs"] == 2
    assert summary["record_bytes"] == 129 and summary["payload"] == 100
    assert summary["drip_ms"] == 50 and summary["timeout_ms"] == 300
    assert summary["deadline_outcome"] == "TimeoutError"
    assert 250 <= summary["deadline_elapsed_ms_median"] <= 450
    assert summary["reset_outcome"] == "returned"
    assert summary["reset_bytes_returned"] == 64
    assert summary["reset_elapsed_ms_median"] >= 5000
    cells = record["cells"]
    assert cells["deadline"]["bytes_returned"] == 0
    assert cells["reset"]["identical_runs"] == 5


def test_ticket_timing():
    record = load("18_ticket_timing")
    summary = record["summary"]
    assert record["order"] == ["immediate", "after_50ms"]
    assert summary["cases"] == 2 and summary["runs_each"] == 5
    assert summary["total_runs"] == 10 and summary["identical"] == 2
    assert summary["ok_runs"] == 2
    assert summary["immediate_delay_ms"] == 0
    assert summary["immediate_ticket_events"] == 2
    assert summary["immediate_readable_now"] is True
    assert summary["after_50ms_delay_ms"] == 50
    assert summary["after_50ms_ticket_events"] == 1
    assert summary["after_50ms_readable_now"] is True
    assert summary["server_num_tickets"] == 2
    cells = record["cells"]
    assert cells["immediate"]["events"] == ["want_read", "want_read"]
    assert cells["after_50ms"]["events"] == ["want_read"]
    assert cells["immediate"]["app_data_ok"] is True
    assert cells["after_50ms"]["direct_recv"] == "SSLWantReadError"


def test_preexisting():
    record = load("10_preexisting")
    assert record["total_posts"] == 103
    assert record["title_hits"] == []
    assert record["slug_collision"] is False
    assert record["title_collision"] is False
    assert record["new_title_chars"] == 68
    assert record["new_slug"] == (
        "ssl-sslwantreaderror-the-operation-did-not-complete-wait-on-what")
