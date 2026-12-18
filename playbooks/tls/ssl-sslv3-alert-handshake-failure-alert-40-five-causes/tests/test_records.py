"""The recorded results checked against each other: consistency, counts and wire bytes."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
MATRIX = json.loads((RESULTS / "02_matrix.json").read_text(encoding="utf-8"))
CLI = json.loads((RESULTS / "03_cli.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "04_sources.json").read_text(encoding="utf-8"))
MIDDLEBOX = json.loads((RESULTS / "05_middlebox.json").read_text(encoding="utf-8"))
HELLO = json.loads((RESULTS / "06_clienthello.json").read_text(encoding="utf-8"))

SUMMARY = MATRIX["summary"]


def test_host_record() -> None:
    assert HOST["runs_per_cell"] == 5
    assert HOST["host"]["has_tls13"] is True
    assert HOST["host"]["alpn_supported"] is True
    assert HOST["host"]["sni_supported"] is True
    assert HOST["host"]["default_cipher_count"] >= 3
    assert HOST["host"]["openssl_bin"].startswith("OpenSSL ")
    assert any("localhost" in line for line in HOST["certificates"]["server_x509"])


def test_matrix_has_eighteen_cells_of_five_runs() -> None:
    assert MATRIX["cells"] == 18
    assert MATRIX["attempts"] == 90
    assert len(MATRIX["summary"]) == 18
    for cell, row in SUMMARY.items():
        assert row["runs"] == 5, cell
        assert len(MATRIX["runs"][cell]) == 5, cell
        assert row["client_reason_consistent"] is True, cell
        assert row["server_reason_consistent"] is True, cell
        assert row["alert_consistent"] is True, cell


def test_outcomes_are_consistent_across_the_five_runs() -> None:
    for cell, row in SUMMARY.items():
        runs = MATRIX["runs"][cell]
        outcomes = []
        for run in runs:
            if run.get("client_exc"):
                outcomes.append("handshake_error")
            elif run.get("client_after"):
                outcomes.append("read_error")
            elif run.get("client_handshake") == "ok":
                outcomes.append("ok")
            else:
                outcomes.append("eof")
        assert set(outcomes) == {row["client_outcome"]}, (cell, outcomes)


def test_server_sent_alerts_are_fatal_seven_byte_records() -> None:
    for cell, row in SUMMARY.items():
        alert = row["alert"]
        if alert is None:
            continue
        raw = bytes.fromhex(alert["hex"])
        assert len(raw) == 7, cell
        assert raw[0] == 21 and raw[1:3] == b"\x03\x03" and raw[3:5] == b"\x00\x02", cell
        assert raw[5] == 2 and alert["level"] == 2, cell
        assert raw[6] == alert["number"], cell
        assert alert["record_len"] == 7, cell


def test_alert_number_sets() -> None:
    sent = {row["alert"]["number"] for row in SUMMARY.values() if row["alert"]}
    assert sent == {40, 48, 70, 112}
    assert SUMMARY["tls12_cipher_mismatch"]["alert"]["number"] == 40
    assert SUMMARY["tls12_server_min_13"]["alert"]["number"] == 70
    assert SUMMARY["tls12_client_min_13"]["alert"]["number"] == 70
    assert SUMMARY["tls12_client_cert_untrusted"]["alert"]["number"] == 48
    assert SUMMARY["tls12_sni_unknown"]["alert"]["number"] == 112
    assert SUMMARY["tls13_sni_unknown"]["alert"]["number"] == 112


def test_client_sent_alert_on_hostname_mismatch() -> None:
    for cell in ("tls12_hostname_mismatch", "tls13_hostname_mismatch"):
        row = SUMMARY[cell]
        assert row["client_reason"] == "CERTIFICATE_VERIFY_FAILED"
        assert row["client_alert"]["number"] == 42
        assert row["client_alert"]["hex"] == "1503030002022a"


def test_handshake_success_counts() -> None:
    for cell in ("control_tls12", "control_tls13", "alpn_mismatch", "alpn_match"):
        assert SUMMARY[cell]["client_outcome"] == "ok"
        assert SUMMARY[cell]["client_handshake_ok_runs"] == 5
    for cell in ("tls13_client_cert_missing", "tls13_client_cert_untrusted"):
        assert SUMMARY[cell]["client_outcome"] == "read_error"
        assert SUMMARY[cell]["client_handshake_ok_runs"] == 5
        assert SUMMARY[cell]["client_failed_at_handshake_runs"] == 0
    for cell in ("tls12_cipher_mismatch", "tls12_client_cert_missing", "tls12_server_min_13"):
        assert SUMMARY[cell]["client_outcome"] == "handshake_error"
        assert SUMMARY[cell]["client_handshake_ok_runs"] == 0


def test_alpn_mismatch_is_not_a_failure() -> None:
    mismatch = SUMMARY["alpn_mismatch"]
    assert mismatch["client_outcome"] == "ok"
    assert mismatch["alpn_client"] is None and mismatch["alpn_server"] is None
    match = SUMMARY["alpn_match"]
    assert match["alpn_client"] == "http/1.1" and match["alpn_server"] == "http/1.1"


def test_plain_http_to_tls_port_sends_nothing_back() -> None:
    row = SUMMARY["plain_http_to_tls"]
    assert row["server_reason"] == "HTTP_REQUEST"
    assert row["server_bytes"]["median"] == 0
    assert row["client_outcome"] == "eof"
    assert row["client_recv"] == ""
    assert row["client_bytes"]["median"] == 35


def test_tls_to_plain_http_fails_on_the_client() -> None:
    row = SUMMARY["tls_to_plain_http"]
    assert row["client_reason"] == "WRONG_VERSION_NUMBER"
    assert row["server_reason"] is None
    assert row["plain_server_recv_first_bytes"] == "16030105f0010005"
    assert row["server_bytes"]["median"] == 66


def test_tls13_encrypted_alerts_are_type_23_records() -> None:
    for cell in ("tls13_client_cert_missing", "tls13_client_cert_untrusted"):
        row = SUMMARY[cell]
        assert row["alert"] is None
        assert row["encrypted_alert"] is True
        assert row["server_to_client_last_record"]["type"] == 23
        assert row["server_to_client_last_record"]["length"] == 19
    sni = SUMMARY["tls13_sni_unknown"]
    assert sni["encrypted_alert"] is False
    assert sni["alert"]["number"] == 112
    assert sni["server_bytes"]["median"] == 7


def test_cli_cells() -> None:
    assert CLI["runs_per_cell"] == 5
    assert len(CLI["summary"]) == 4
    for cell, row in CLI["summary"].items():
        assert row["runs"] == 5, cell
        assert row["alert_number_consistent"] is True, cell
        assert row["client_error_consistent"] is True, cell
        assert row["server_error_consistent"] is True, cell
        assert row["established_runs"] == 0, cell
    assert CLI["summary"]["tls13_suite_mismatch"]["alert_number"] == 40
    assert CLI["summary"]["tls13_sigalg_mismatch"]["alert_number"] == 40
    assert CLI["summary"]["tls12_cipher_mismatch"]["alert_number"] == 40
    assert CLI["summary"]["tls12_version_mismatch"]["alert_number"] == 70
    assert "no shared cipher" in CLI["summary"]["tls13_suite_mismatch"]["server_error"]
    assert "no suitable signature algorithm" in \
        CLI["summary"]["tls13_sigalg_mismatch"]["server_error"]
    assert "unsupported protocol" in CLI["summary"]["tls12_version_mismatch"]["server_error"]
    for cell in ("tls13_suite_mismatch", "tls13_sigalg_mismatch", "tls12_cipher_mismatch"):
        assert "ssl/tls alert handshake failure" in CLI["summary"][cell]["client_error"]
        assert "SSL alert number 40" in CLI["summary"][cell]["client_error"]


def test_sources_verified() -> None:
    assert SOURCES["quote_count"] == 15
    assert SOURCES["found_count"] == 15
    assert SOURCES["missing"] == []
    for key, row in SOURCES["quotes"].items():
        assert row["found"] is True, key
        assert len(row["quote"]) > 20, key
    assert SOURCES["sources"]["rfc8446"]["bytes"] > 300000
    assert SOURCES["sources"]["rfc5246"]["bytes"] > 200000


def test_hostname_mismatch_client_alert_is_seven_bytes() -> None:
    for cell in ("tls12_hostname_mismatch", "tls13_hostname_mismatch"):
        row = SUMMARY[cell]
        assert row["client_alert"]["number"] == 42
        assert row["client_alert"]["record_len"] == 7
        assert len(bytes.fromhex(row["client_alert"]["hex"])) == 7


def test_middlebox_variant_records() -> None:
    assert MIDDLEBOX["runs_per_variant"] == 5
    assert MIDDLEBOX["default_context_option_set"] is True
    assert MIDDLEBOX["option"] == "ssl.OP_ENABLE_MIDDLEBOX_COMPAT"
    default = MIDDLEBOX["variants"]["default"]["summary"]
    cleared = MIDDLEBOX["variants"]["cleared"]["summary"]
    assert default["option_set"] is True and cleared["option_set"] is False
    for variant in (default, cleared):
        assert variant["runs"] == 5
        assert variant["client_reason"] == "CERTIFICATE_VERIFY_FAILED"
        assert variant["server_reason"] == "SSLV3_ALERT_BAD_CERTIFICATE"
        assert variant["client_reason_consistent"] is True
        assert variant["server_reason_consistent"] is True
        assert variant["client_alert_consistent"] is True
    assert default["client_alert_runs"] == 5
    assert default["client_alert_record_len"] == 7
    assert default["client_alert_number"] == 42
    assert default["client_alert_hex"] == "1503030002022a"
    assert default["client_last_record_type"] == 21
    assert default["client_last_record_length"] == 2
    assert cleared["client_alert_runs"] == 0
    assert cleared["client_alert_hex"] is None
    assert cleared["client_alert_record_len"] == 0
    assert cleared["client_last_record_type"] == 23
    assert cleared["client_last_record_length"] == 19
    assert cleared["client_last_record_raw_len"] == 24


def test_clienthello_key_share_record() -> None:
    assert HELLO["runs_per_variant"] == 5
    variants = HELLO["variants"]
    python_row = variants["python_default"]["summary"]
    assert python_row["record_len"] == SUMMARY["tls12_client_min_13"]["client_bytes"]["median"]
    assert python_row["record_len"] == 1478
    shares = python_row["key_shares"]
    assert shares[0]["group_name"] == "X25519MLKEM768" and shares[0]["key_len"] == 1216
    assert shares[1]["group_name"] == "X25519" and shares[1]["key_len"] == 32
    assert variants["openssl_groups_X25519"]["summary"]["record_len"] == 226
    assert variants["openssl_groups_X25519MLKEM768"]["summary"]["record_len"] == 1402
    assert all(row["consistent"] for row in variants.values())
