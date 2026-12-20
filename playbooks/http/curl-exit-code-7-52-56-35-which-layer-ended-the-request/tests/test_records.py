"""The recorded cells: 62 endings, 7 runs each, exit code and message checked."""
from __future__ import annotations

import json
from pathlib import Path

import curlguard

HERE = Path(__file__).resolve().parent.parent
RESULTS = HERE / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
CELLS_RECORD = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "03_sources.json").read_text(encoding="utf-8"))
C = CELLS_RECORD["cells"]

EXPECTED_EXIT = {
    "refused_port": 7, "proxy_refused": 7, "unix_socket_missing": 7,
    "dns_nxdomain": 6, "backlog_full_connect_timeout": 28,
    "empty_after_read_fin": 52, "half_close_wr": 52, "partial_status_fin": 52,
    "cl100_no_body_fin": 18, "cl100_half_fin": 18, "cl5_noterm_fin": 18,
    "chunked_trunc_fin": 18,
    "close_on_accept": 56, "rst_on_accept": 56, "read_then_rst": 56,
    "cl100_half_rst": 56, "chunked_trunc_rst": 56,
    "tls_plain_close": 35, "tls_plain_http_reply": 35, "tls_ssh_banner": 35,
    "tls_hello_then_close": 35, "tls_hello_then_rst": 35,
    "tls_client13_server12": 35, "tls_client12_server13": 35,
    "tls_no_shared_cipher": 35, "tls12_client_cert_missing": 35,
    "tls13_client_cert_missing": 56,
    "ok_200": 0, "status_line_only_fin": 0, "http10_eof_body": 0,
    "garbage_http09": 1, "garbage_http09_allowed": 0, "http2_prior_close": 16,
    "stall_max_time": 28, "fail_404": 22, "fail_with_body_404": 22,
    "writeout_52": 52,
    "tls_ok_insecure": 0, "tls_verify_selfsigned": 60, "tls_cacert_trusted": 0,
    "tls12_client_ok": 0, "tls13_client_cert_given": 0, "tls_local_cert_no_key": 58,
    "retry52_default": 52, "retry52_all": 0, "retry56_default": 56, "retry56_all": 0,
    "retry35_default": 35, "retry35_all": 0, "retry18_default": 18, "retry18_all": 0,
    "retry7_default": 7, "retry7_connrefused": 7, "retry7_all": 7,
    "retry28_default": 28, "retry60_default": 60, "retry60_all": 60,
    "retry58_default": 58, "retry58_all": 58, "retry22_default": 22, "retry22_all": 0,
    "retry_backoff_exhausted": 52,
}


def test_host_is_the_curl_build_the_article_names():
    assert HOST["curl_version"] == "8.14.1"
    assert HOST["libcurl"] == "8.14.1"
    assert HOST["openssl"] == "3.5.10"
    assert HOST["python"] == "3.12.16"
    assert HOST["kernel"] == "6.12.118-guest-1.2"
    assert HOST["machine"] == "x86_64"
    assert HOST["cpus"] == 4
    assert HOST["manual_lines"] == 7250


def test_62_cells_seven_runs_each_434_runs():
    assert CELLS_RECORD["runs_each"] == 7
    assert len(C) == 62
    assert set(C) == set(EXPECTED_EXIT)
    assert sum(len(cell["runs"]) for cell in C.values()) == 434
    for name, cell in C.items():
        assert len(cell["runs"]) == 7, name
        assert len(cell["summary"]["exits"]) == 1, name
        assert cell["summary"]["stable"] is True, name
        assert cell["summary"]["exit"] == EXPECTED_EXIT[name], name
        assert all(run["exit"] == EXPECTED_EXIT[name] for run in cell["runs"]), name
        counts = sum(cell["summary"]["message_counts"].values())
        assert counts == 7, name


def test_durations_are_ordered_and_positive():
    for name, cell in C.items():
        stats = cell["summary"]["duration_ms"]
        assert 0 < stats["min"] <= stats["median"] <= stats["max"], name


def test_each_headline_code_carries_the_recorded_message():
    def message(name):
        return C[name]["summary"]["message"]

    assert message("refused_port") == ("Failed to connect to 127.0.0.1 port {port} "
                                       "after {ms} ms: Could not connect to server")
    assert message("empty_after_read_fin") == "Empty reply from server"
    assert message("partial_status_fin") == "Empty reply from server"
    assert message("read_then_rst") == "Recv failure: Connection reset by peer"
    assert message("close_on_accept") == "Recv failure: Connection reset by peer"
    assert message("cl100_no_body_fin") == "end of response with 100 bytes missing"
    assert message("cl100_half_fin") == "end of response with 90 bytes missing"
    assert message("chunked_trunc_fin") == ("transfer closed with outstanding read data "
                                            "remaining")
    assert message("cl5_noterm_fin") == "transfer closed with 5 bytes remaining to read"
    assert message("tls_hello_then_close") == (
        "TLS connect error: error:0A000126:SSL routines::unexpected eof while reading")
    assert message("tls_hello_then_rst") == "Recv failure: Connection reset by peer"
    assert message("tls_plain_close") == "Send failure: Broken pipe"
    assert message("tls_plain_http_reply").endswith("SSL routines::wrong version number")
    assert message("tls_client13_server12").endswith(
        "SSL routines::tlsv1 alert protocol version")
    assert message("tls_no_shared_cipher").endswith(
        "SSL routines::ssl/tls alert handshake failure")
    assert message("tls13_client_cert_missing").endswith(
        "SSL routines::tlsv13 alert certificate required, errno 0")
    assert message("tls12_client_cert_missing").endswith(
        "SSL routines::ssl/tls alert handshake failure")
    assert message("tls_verify_selfsigned") == "SSL certificate problem: self-signed certificate"
    assert message("backlog_full_connect_timeout") == "Connection timed out after {ms} milliseconds"
    assert message("stall_max_time").startswith("Operation timed out after {ms} milliseconds")


def test_every_exit_code_has_a_curlguard_entry():
    for code in set(EXPECTED_EXIT.values()):
        entry = curlguard.classify(code)
        assert entry.layer != "unknown" or code not in curlguard.CODES
        assert entry.code == code


def test_the_same_ending_with_a_fin_and_with_a_reset_splits_52_18_from_56():
    assert C["empty_after_read_fin"]["summary"]["exit"] == 52
    assert C["read_then_rst"]["summary"]["exit"] == 56
    assert C["cl100_half_fin"]["summary"]["exit"] == 18
    assert C["cl100_half_rst"]["summary"]["exit"] == 56
    assert C["chunked_trunc_fin"]["summary"]["exit"] == 18
    assert C["chunked_trunc_rst"]["summary"]["exit"] == 56


def test_controls_that_return_zero():
    for name in ("ok_200", "status_line_only_fin", "http10_eof_body",
                 "garbage_http09_allowed", "tls_ok_insecure", "tls_cacert_trusted",
                 "tls12_client_ok", "tls13_client_cert_given"):
        assert C[name]["summary"]["exit"] == 0, name
        assert C[name]["summary"]["stderr_lines"] == 0, name


def test_verify_and_local_certificate_are_not_35():
    assert C["tls_verify_selfsigned"]["summary"]["exit"] == 60
    assert C["tls_verify_selfsigned"]["summary"]["stderr_lines"] == 5
    assert C["tls_local_cert_no_key"]["summary"]["exit"] == 58
    assert C["tls_local_cert_no_key"]["summary"]["message"].startswith(
        "unable to set private key file:")


def test_writeout_field_prints_exitcode_and_errormsg():
    summary = C["writeout_52"]["summary"]
    assert summary["exit"] == 52
    assert summary["stdout"] == "52|Empty reply from server|000"


def test_retry_cells_show_the_connection_count():
    for name in ("retry52_default", "retry56_default", "retry35_default", "retry18_default"):
        assert C[name]["summary"]["conns"]["median"] == 1, name
        assert C[name]["summary"]["exit"] != 0, name
    for name, message in (("retry52_all", "Empty reply from server"),
                          ("retry56_all", "Recv failure: Connection reset by peer"),
                          ("retry35_all", "TLS connect error: error:0A000126:SSL routines::"
                                          "unexpected eof while reading"),
                          ("retry18_all", "end of response with 90 bytes missing")):
        summary = C[name]["summary"]
        assert summary["exit"] == 0, name
        assert summary["conns"]["median"] == 2, name
        assert summary["stderr_lines"] == 1, name
        assert summary["message"] == message, name


def test_retry_waited_about_one_second_and_exited_zero_with_the_first_error_on_stderr():
    for name in ("retry52_all", "retry56_all", "retry35_all", "retry18_all"):
        stats = C[name]["summary"]["duration_ms"]
        assert 900 <= stats["median"] <= 1300, name
        assert C[name]["summary"]["stderr_lines"] == 1, name
        assert C[name]["summary"]["conn_gaps_ms"][0] >= 900, name


def test_plain_retry_did_not_retry_7_and_connrefused_did():
    assert C["retry7_default"]["summary"]["duration_ms"]["max"] < 300
    assert C["retry7_default"]["summary"]["stderr_lines"] == 1
    assert 900 <= C["retry7_connrefused"]["summary"]["duration_ms"]["median"] <= 1300
    assert C["retry7_connrefused"]["summary"]["stderr_lines"] == 2
    assert 900 <= C["retry7_all"]["summary"]["duration_ms"]["median"] <= 1300
    assert C["retry7_all"]["summary"]["stderr_lines"] == 2


def test_plain_retry_did_retry_28_a_timeout():
    stats = C["retry28_default"]["summary"]["duration_ms"]
    assert 1300 <= stats["median"] <= 2000
    assert C["retry28_default"]["summary"]["stderr_lines"] == 2
    assert C["retry28_default"]["summary"]["exit"] == 28
    plain = C["backlog_full_connect_timeout"]["summary"]["duration_ms"]
    assert 300 <= plain["median"] <= 500


def test_plain_retry_left_60_58_22_alone_and_retry_all_errors_reached_a_second_connection():
    for name in ("retry60_default", "retry58_default", "retry22_default"):
        assert C[name]["summary"]["conns"]["median"] == 1, name
        assert C[name]["summary"]["exits"] == {str(EXPECTED_EXIT[name]): 7}, name
    assert C["retry60_default"]["summary"]["exit"] == 60
    assert C["retry60_default"]["summary"]["stderr_lines"] == 5
    assert C["retry60_default"]["summary"]["message"] == "SSL certificate problem: self-signed certificate"
    assert C["retry58_default"]["summary"]["exit"] == 58
    assert C["retry58_default"]["summary"]["stderr_lines"] == 1
    assert C["retry58_default"]["summary"]["message"].startswith("unable to set private key file:")
    assert C["retry22_default"]["summary"]["exit"] == 22
    assert C["retry22_default"]["summary"]["stderr_lines"] == 1
    assert C["retry22_default"]["summary"]["message"] == "The requested URL returned error: 404"
    for name in ("retry60_all", "retry58_all", "retry22_all"):
        assert C[name]["summary"]["conns"]["median"] == 2, name
        assert 900 <= C[name]["summary"]["duration_ms"]["median"] <= 1300, name
    assert C["retry60_all"]["summary"]["exit"] == 60
    assert C["retry60_all"]["summary"]["stderr_lines"] == 10
    assert C["retry58_all"]["summary"]["exit"] == 58
    assert C["retry58_all"]["summary"]["stderr_lines"] == 2
    assert C["retry22_all"]["summary"]["exit"] == 0
    assert C["retry22_all"]["summary"]["stderr_lines"] == 1


def test_two_retries_make_three_connections_with_doubling_backoff():
    summary = C["retry_backoff_exhausted"]["summary"]
    assert summary["exit"] == 52
    assert summary["conns"]["median"] == 3
    assert summary["stderr_lines"] == 3
    first, second = summary["conn_gaps_ms"]
    assert 800 <= first <= 1300 and 1700 <= second <= 2400
    assert 2600 <= summary["duration_ms"]["median"] <= 3600


def test_quotations_are_all_in_the_saved_manual():
    assert SOURCES["total"] == 16
    assert SOURCES["verified"] == 16
    assert SOURCES["missing"] == []
    for record in SOURCES["quotes"]:
        assert record["found"] is True
        assert record["line_start"] <= record["line_end"]
