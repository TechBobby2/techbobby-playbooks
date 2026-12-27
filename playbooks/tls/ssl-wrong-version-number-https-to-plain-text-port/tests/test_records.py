"""The JSON every probe wrote: counts, messages and the relations the article quotes."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
GREET = json.loads((RESULTS / "02_greetings.json").read_text(encoding="utf-8"))
CLIENTS = json.loads((RESULTS / "03_clients.json").read_text(encoding="utf-8"))
SERVER = json.loads((RESULTS / "04_server_side.json").read_text(encoding="utf-8"))
SPREAD = json.loads((RESULTS / "05_spread.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "06_sources.json").read_text(encoding="utf-8"))
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))
QUICKFIX = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
SNIPPETS = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
TIMING = json.loads((RESULTS / "12_timing.json").read_text(encoding="utf-8"))
AFTER_RECORD = json.loads((RESULTS / "14_after_first.json").read_text(encoding="utf-8"))


def test_host_record():
    assert HOST["python"] == "3.12.16"
    assert HOST["openssl"].startswith("OpenSSL 3.5.10")
    assert HOST["kernel"] == "6.12.123-guest-1.2"
    assert HOST["uid"] == 1000 and HOST["machine"] == "x86_64"
    assert HOST["ssl"]["default_context_minimum"] == "TLSv1_2"
    assert HOST["ssl"]["default_context_maximum"] == "MAXIMUM_SUPPORTED"
    assert HOST["ssl"]["default_context_check_hostname"] is True
    assert HOST["ssl"]["default_context_verify_mode"] == 2
    assert HOST["ssl"]["default_ciphers"] == 17
    assert HOST["exceptions"]["sslerror_is_oserror"] is True
    assert HOST["exceptions"]["ssleoferror_is_sslerror"] is True
    assert HOST["exceptions"]["sample_errno"] == 1
    assert "SSLEOFError -> SSLError -> OSError" in HOST["exceptions"]["ssleoferror_mro"]
    assert HOST["versions"]["requests"] == "2.34.2" and HOST["versions"]["httpx"] == "0.28.1"
    assert "curl 8.14.1" in HOST["versions"]["curl_cli"]


def test_greeting_meta_and_outcomes():
    meta = GREET["meta"]
    assert meta["cells"] == 42 and meta["runs_each"] == 5 and meta["calls"] == 210
    assert meta["groups"] == {"greeting": 12, "framing": 14, "request": 11, "close": 5}
    assert meta["outcomes"] == {"WRONG_VERSION_NUMBER": 20, "UNEXPECTED_MESSAGE": 6,
                                "SSLV3_ALERT_HANDSHAKE_FAILURE": 2,
                                "TLSV1_ALERT_PROTOCOL_VERSION": 1, "HTTP_REQUEST": 8,
                                "HTTPS_PROXY_REQUEST": 1, "UNEXPECTED_EOF_WHILE_READING": 3,
                                "TimeoutError": 1}
    assert meta["all_identical"] is True
    for name, cell in GREET["cells"].items():
        assert cell["runs"] == 5 and cell["identical_runs"] == 5, name


def test_greeting_cells_values():
    cells = GREET["cells"]
    wrong = ["http_400_nginx", "http_301_https", "http_200_ok", "ssh_banner", "smtp_banner",
             "ftp_banner", "pop3_banner", "imap_banner", "redis_error", "redis_pong",
             "mysql_greeting", "memcached_error", "record_ssl2_version", "record_zero_version",
             "ssl2_clienthello", "zero_five", "request_lower_get", "request_get_no_space",
             "alert_bad_record_version", "five_bytes_then_close"]
    for name in wrong:
        assert cells[name]["outcome"] == "WRONG_VERSION_NUMBER", name
    assert cells["http_400_nginx"]["first5_ascii"] == "HTTP/"
    assert cells["http_400_nginx"]["first5_hex"] == "48 54 54 50 2f"
    assert cells["request_get"]["outcome"] == "HTTP_REQUEST"
    assert cells["request_connect"]["outcome"] == "HTTPS_PROXY_REQUEST"
    assert cells["alert_handshake_failure"]["outcome"] == "SSLV3_ALERT_HANDSHAKE_FAILURE"
    assert cells["alert_protocol_version"]["outcome"] == "TLSV1_ALERT_PROTOCOL_VERSION"
    assert cells["record_handshake_0303"]["outcome"] == "UNEXPECTED_MESSAGE"
    assert cells["echo_clienthello"]["outcome"] == "UNEXPECTED_MESSAGE"
    assert cells["echo_clienthello"]["first5_hex"].startswith("16 03 01")
    for name in ("close_after_hello", "one_byte_then_close", "four_bytes_then_close"):
        assert cells[name]["outcome"] == "UNEXPECTED_EOF_WHILE_READING", name
        assert cells[name]["errno"] == 8
    assert cells["silent_250ms_timeout"]["outcome"] == "TimeoutError"
    assert cells["silent_250ms_timeout"]["code_line"] == 994
    assert cells["http_400_nginx"]["errno"] == 1 and cells["http_400_nginx"]["library"] == "SSL"
    assert cells["http_400_nginx"]["code_line"] == 1011


def test_clients():
    meta = CLIENTS["meta"]
    assert meta == {"cells": 10, "runs_each": 5, "calls": 50, "all_identical": True,
                    "greeting": "http_400_nginx"}
    cells = CLIENTS["cells"]
    for name, cell in cells.items():
        assert cell["outcome"] == "WRONG_VERSION_NUMBER", name
        assert cell["identical_runs"] == 5, name
    assert cells["ssl_wrap_socket"]["reason"] == "WRONG_VERSION_NUMBER"
    assert cells["ssl_verified"]["reason"] == "WRONG_VERSION_NUMBER"
    assert cells["ssl_tls13_only"]["reason"] == "WRONG_VERSION_NUMBER"
    assert cells["urllib"]["class"] == "URLError"
    assert cells["urllib"]["nested_reason"] == "WRONG_VERSION_NUMBER"
    assert cells["requests"]["class"] == "SSLError"
    assert cells["requests"]["module"] == "requests.exceptions"
    assert cells["httpx"]["class"] == "ConnectError"
    assert cells["curl_cli"]["exit_code"] == 35 and cells["curl_cli"]["error_code"] == "0A00010B"
    assert cells["curl_cli"]["message"].startswith("curl: (35) TLS connect error:")
    assert cells["openssl_s_client"]["function"] == "tls_validate_record_header"
    assert cells["openssl_s_client"]["source_line"] == 77
    assert cells["openssl_s_client"]["source_file"].endswith("tlsany_meth.c")
    assert cells["openssl_s_client"]["handshake_read_bytes"] == 5
    assert cells["openssl_s_client"]["exit_code"] == 1


def test_server_side():
    meta = SERVER["meta"]
    assert meta["cells"] == 9 and meta["runs_each"] == 5 and meta["calls"] == 45
    assert meta["all_identical"] is True
    cells = SERVER["cells"]
    assert cells["server_plain_get"]["server"]["reason"] == "HTTP_REQUEST"
    assert cells["server_plain_post"]["server"]["reason"] == "HTTP_REQUEST"
    assert cells["server_http_response"]["server"]["reason"] == "WRONG_VERSION_NUMBER"
    assert cells["server_ssh_banner"]["server"]["reason"] == "WRONG_VERSION_NUMBER"
    assert cells["server_close_now"]["server"]["class"] == "SSLEOFError"
    assert cells["server_close_now"]["server"]["errno"] == 8
    assert cells["server_silent_350ms"]["server"]["class"] == "TimeoutError"
    assert cells["server_silent_350ms"]["server"]["code_line"] == 994
    assert cells["server_tls13_client"]["server"]["version"] == "TLSv1.3"
    assert cells["server_tls12_client"]["server"]["version"] == "TLSv1.2"
    assert cells["server_tls13_client_tls12"]["server"]["reason"] == "UNSUPPORTED_PROTOCOL"
    assert cells["server_tls13_client_tls12"]["client"]["reason"] == "TLSV1_ALERT_PROTOCOL_VERSION"


def test_spread_and_timing():
    assert SPREAD["meta"] == {"cells": 10, "sessions": 5, "runs_each": 5, "runs_total": 250}
    for name, cell in SPREAD["cells"].items():
        assert cell["runs"] == 25 and cell["min"] <= cell["median"] <= cell["max"], name
    assert SPREAD["cells"]["ssh_wvn_us"]["outcome"] == "WRONG_VERSION_NUMBER"
    assert SPREAD["cells"]["get_http_request_us"]["outcome"] == "HTTP_REQUEST"
    medians = [cell["median"] for cell in SPREAD["cells"].values()]
    assert min(medians) == SPREAD["cells"]["ssh_wvn_us"]["median"]
    assert max(medians) == SPREAD["cells"]["hs_garbage_us"]["median"]
    assert TIMING["meta"] == {"cells": 10, "sessions": 5, "rounds_each": 9, "runs_total": 450}
    for name in ("explain_us", "record_header_us", "from_text_us", "gate_us"):
        assert TIMING["cells"][name]["median_us"] < 100, name


def test_sources_and_module_records():
    assert SOURCES["total"] == 42 and SOURCES["verified"] == 42
    assert SOURCES["docs_total"] == 17 and SOURCES["source_total"] == 25
    assert SOURCES["missing"] == []
    assert MODULE["constants"] == {"content_types": 4, "record_versions": 5, "http_prefixes": 8,
                                   "gates": 10, "samples": 4}
    assert MODULE["from_text"]["reason"] == "WRONG_VERSION_NUMBER"
    assert MODULE["from_text"]["errno"] == 1 and MODULE["from_text"]["code_line"] == 1011
    gates = {name: record["gate"] for name, record in MODULE["explains"].items()}
    assert gates == {
        "http_400": "plain-text-port", "ssh_banner": "plain-text-port",
        "zero_bytes": "plain-text-port", "get_request": "http-request",
        "connect_request": "https-proxy-request", "short_http": "unexpected-eof",
        "handshake_timeout": "handshake-timeout",
        "alert_protocol_version": "alert-protocol-version",
        "alert_handshake_failure": "alert-handshake-failure",
        "unexpected_message": "unexpected-message",
        "wrong_version_valid_header": "unexpected-message",
        "record_layer_failure": "record-layer-failure",
    }
    assert MODULE["explains"]["wrong_version_valid_header"]["header"]["version"] == "0x0301"
    assert MODULE["explains"]["record_layer_failure"]["reason"] == "RECORD_LAYER_FAILURE"
    assert MODULE["layer_only"] == {"reason": None, "library": "SSL", "code_line": 1011,
                                    "reason_of": "RECORD_LAYER_FAILURE"}
    assert len(MODULE["roundtrip"]) == 9 and all(row["round_trip"] for row in MODULE["roundtrip"])
    assert any(row["message"] == "[SSL] record layer failure (_ssl.c:1011)"
               for row in MODULE["roundtrip"])
    assert MODULE["headers"]["nginx_400"]["version"] == "0x5454"
    assert MODULE["headers"]["four_bytes"] == {"enough": False, "bytes": 4}
    assert MODULE["cli"]["json"]["returncode"] == 0
    assert '"gate": "plain-text-port"' in MODULE["cli"]["json"]["stdout"]
    assert MODULE["cli"]["layer_failure"]["returncode"] == 0
    assert MODULE["cli"]["layer_failure"]["stdout"].startswith(
        "RECORD_LAYER_FAILURE: gate record-layer-failure")
    assert MODULE["cli"]["curl"]["returncode"] == 0
    assert MODULE["cli"]["curl"]["stdout"].startswith(
        "WRONG_VERSION_NUMBER: gate plain-text-port")
    assert '"errno": null' in MODULE["cli"]["curl_json"]["stdout"]


def test_after_first_record_cells():
    meta = AFTER_RECORD["meta"]
    assert meta["cells"] == 5 and meta["runs_each"] == 5 and meta["calls"] == 25
    assert meta["all_identical"] is True
    cells = AFTER_RECORD["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 5, name
    client = cells["client_after_first_0200"]
    assert client["class"] == "SSLError" and client["reason"] is None
    assert client["library"] == "SSL" and client["errno"] == 1 and client["code_line"] == 1011
    assert client["message"] == "[SSL] record layer failure (_ssl.c:1011)"
    assert client["payload_first5"] == "16 03 03 00 04"
    assert client["alert_bytes"] == "15 03 03 00 02 02 46"
    assert client["alert_level"] == 2 and client["alert_description"] == 70
    assert client["alert_description_name"] == "protocol_version"
    control = cells["client_after_first_0303"]
    assert control["outcome"] == "UNEXPECTED_EOF_WHILE_READING" and control["alert_bytes"] == ""
    server = cells["server_after_negotiation_0301"]
    assert server["server"]["message"] == "[SSL] record layer failure (_ssl.c:1011)"
    assert server["server"]["reason"] is None
    assert server["alert_description"] == 70
    assert server["client_hello_first5"] == "16 03 01 00 b2"
    assert server["flight_first5"] == "16 03 03 00 41"
    assert server["second_record_first5"] == "16 03 01 00 05"
    alert = cells["server_alert_0301"]
    assert alert["server"]["reason"] == "WRONG_VERSION_NUMBER"
    assert alert["server"]["message"] == (
        "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)")
    assert alert["alert_bytes"] == "" and alert["server"]["errno"] == 1
    assert alert["second_record_first5"] == "15 03 01 00 02"
    s_client = cells["openssl_s_client_after_first"]
    assert s_client["exit_code"] == 1 and s_client["handshake_read_bytes"] == 14
    assert s_client["error_count"] == 2
    assert s_client["error1_code"] == "0A00010B"
    assert s_client["error1_function"] == "tls_validate_record_header"
    assert s_client["error1_file"].endswith("tlsany_meth.c") and s_client["error1_line"] == 81
    assert s_client["error2_code"] == "0A000139"
    assert s_client["error2_reason"] == "record layer failure"
    assert s_client["error2_file"].endswith("rec_layer_s3.c") and s_client["error2_line"] == 698


def test_quickfix_and_snippets_records():
    assert QUICKFIX["meta"] == {"commands": 5, "runs_each": 5}
    assert all(row["identical_runs"] == 5 and row["status"] == 0 for row in QUICKFIX["commands"])
    assert QUICKFIX["commands"][1]["output_first_line"].startswith(
        "SSLError: [SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)")
    assert QUICKFIX["commands"][2]["output_first_line"] == "200 ok"
    assert QUICKFIX["commands"][3]["output_first_line"].startswith(
        "WRONG_VERSION_NUMBER: gate plain-text-port")
    assert SNIPPETS["meta"]["diff_lines"] == [18]
    assert SNIPPETS["files"]["before"]["identical_runs"] == 5
    assert SNIPPETS["files"]["after"]["identical_runs"] == 5
    assert SNIPPETS["files"]["before"]["stdout"].startswith("SSLError: [SSL: WRONG_VERSION_NUMBER]")
    assert SNIPPETS["files"]["after"]["stdout"] == "200 ok"
