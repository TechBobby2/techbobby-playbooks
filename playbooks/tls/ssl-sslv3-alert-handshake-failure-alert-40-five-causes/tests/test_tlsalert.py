"""Unit and live tests for tlsalert: the recorded reasons, the alert bytes, the live socket."""
from __future__ import annotations

import json
import pathlib
import socket
import ssl
import sys
import threading

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sandbox"))
sys.path.insert(0, str(ROOT / "probes"))

import tlsalert  # noqa: E402
import tlsharness  # noqa: E402

MATRIX = json.loads((ROOT / "results" / "02_matrix.json").read_text(encoding="utf-8"))
CLI = json.loads((ROOT / "results" / "03_cli.json").read_text(encoding="utf-8"))
SUMMARY = MATRIX["summary"]


class FakeSSLError(Exception):
    """The two attributes classify() reads: reason and the message text."""

    def __init__(self, reason: str | None, message: str = "[SSL: X] x") -> None:
        super().__init__(message)
        self.reason = reason


CLIENT_ALERT_CELLS = {
    "tls12_cipher_mismatch": 40,
    "tls12_server_min_13": 70,
    "tls12_client_min_13": 70,
    "tls12_client_cert_missing": 40,
    "tls12_client_cert_untrusted": 48,
    "tls12_sni_unknown": 112,
    "tls12_sni_handshake_failure": 40,
}

POST_HANDSHAKE_CELLS = {
    "tls13_client_cert_missing": 116,
    "tls13_client_cert_untrusted": 48,
}

PLAINTEXT_TLS13_ALERT_CELL = "tls13_sni_unknown"

CLIENT_LOCAL_CELLS = {
    "tls12_hostname_mismatch": "server-certificate-rejected",
    "tls13_hostname_mismatch": "server-certificate-rejected",
    "tls_to_plain_http": "peer-not-tls",
}


@pytest.mark.parametrize("cell,number", sorted(CLIENT_ALERT_CELLS.items()))
def test_recorded_client_reason_maps_to_alert(cell: str, number: int) -> None:
    row = SUMMARY[cell]
    assert tlsalert.alert_from_reason(row["client_reason"]) == number
    failure = tlsalert.classify(FakeSSLError(row["client_reason"], row["client_message"]))
    assert failure is not None
    assert failure.alert == number
    assert failure.alert_name == tlsalert.ALERTS[number]
    assert failure.side == "peer"
    assert failure.phase == "handshake"
    assert failure.post_handshake is False


@pytest.mark.parametrize("cell", sorted(CLIENT_ALERT_CELLS) + [PLAINTEXT_TLS13_ALERT_CELL])
def test_alerts_recorded_on_the_wire_match_the_reason(cell: str) -> None:
    """The number in the reason is the description byte the server put on the wire."""
    row = SUMMARY[cell]
    alert = row["alert"]
    expected = CLIENT_ALERT_CELLS.get(cell, 112)
    assert alert is not None
    level, description = tlsalert.parse_alert_record(bytes.fromhex(alert["hex"]))
    assert description == expected
    assert level == 2
    assert len(bytes.fromhex(alert["hex"])) == 7
    assert row["encrypted_alert"] is False


@pytest.mark.parametrize("cell,number", sorted(POST_HANDSHAKE_CELLS.items()))
def test_post_handshake_alerts_are_encrypted_on_the_wire(cell: str, number: int) -> None:
    row = SUMMARY[cell]
    assert row["alert"] is None
    assert row["encrypted_alert"] is True
    assert row["client_reason"] and tlsalert.alert_from_reason(row["client_reason"]) == number
    assert row["server_to_client_last_record"]["type"] == 23
    assert row["server_to_client_last_record"]["type_name"] == "application_data"


def test_post_handshake_cells_fail_on_read() -> None:
    for cell in ("tls13_client_cert_missing", "tls13_client_cert_untrusted"):
        row = SUMMARY[cell]
        assert row["client_outcome"] == "read_error"
        assert row["client_handshake_ok_runs"] == row["runs"] == 5
        failure = tlsalert.classify(FakeSSLError(row["client_reason"], row["client_message"]),
                                    phase="read")
        assert failure is not None
        assert failure.post_handshake is True
        assert failure.phase == "read"


@pytest.mark.parametrize("cell,cause", sorted(CLIENT_LOCAL_CELLS.items()))
def test_local_reasons_have_no_alert(cell: str, cause: str) -> None:
    row = SUMMARY[cell]
    failure = tlsalert.classify(FakeSSLError(row["client_reason"], row["client_message"]))
    assert failure is not None
    assert failure.alert is None
    assert failure.alert_name is None
    assert failure.side == "local"
    assert failure.cause == cause


@pytest.mark.parametrize("cell", [
    "tls12_cipher_mismatch", "tls12_server_min_13", "tls12_client_min_13",
    "tls12_client_cert_missing", "tls13_client_cert_missing", "tls12_client_cert_untrusted",
    "tls13_client_cert_untrusted", "tls12_sni_unknown", "tls13_sni_unknown",
    "tls12_sni_handshake_failure", "tls12_hostname_mismatch", "tls13_hostname_mismatch",
    "plain_http_to_tls",
])
def test_server_side_reason_is_classified(cell: str) -> None:
    row = SUMMARY[cell]
    assert row["server_reason"] in tlsalert.SERVER_CAUSES, cell
    failure = tlsalert.classify(FakeSSLError(row["server_reason"], row["server_message"]),
                                role="server")
    assert failure is not None
    assert failure.cause == tlsalert.SERVER_CAUSES[row["server_reason"]]
    assert failure.checks


def test_handshake_failure_checks_cover_the_measured_causes() -> None:
    checks = tlsalert.CHECKS["negotiation"]
    joined = " ".join(checks).lower()
    for needle in ("protocol version", "cipher", "ciphersuites", "signature algorithms",
                   "client certificate", "callback"):
        assert needle in joined
    failure = tlsalert.classify(FakeSSLError("SSLV3_ALERT_HANDSHAKE_FAILURE"))
    assert failure is not None and failure.cause == "negotiation"
    assert failure.checks == checks


def test_is_handshake_failure_is_only_alert_40() -> None:
    assert tlsalert.is_handshake_failure(FakeSSLError("SSLV3_ALERT_HANDSHAKE_FAILURE")) is True
    assert tlsalert.is_handshake_failure(FakeSSLError("TLSV1_ALERT_PROTOCOL_VERSION")) is False
    assert tlsalert.is_handshake_failure(ValueError("not tls")) is False


def test_alert_reason_prefix_is_not_a_protocol_version() -> None:
    assert tlsalert.alert_from_reason("SSLV3_ALERT_HANDSHAKE_FAILURE") == 40
    assert tlsalert.alert_from_reason("TLSV13_ALERT_CERTIFICATE_REQUIRED") == 116
    assert tlsalert.alert_from_reason("TLSV1_ALERT_UNKNOWN_CA") == 48
    assert tlsalert.alert_from_reason("TLSV1_UNRECOGNIZED_NAME") == 112
    assert tlsalert.alert_from_reason("CERTIFICATE_VERIFY_FAILED") is None
    assert tlsalert.alert_from_reason(None) is None


def test_alert_record_round_trip() -> None:
    record = tlsalert.alert_record(40)
    assert record.hex() == "15030300020228"
    assert len(record) == 7
    assert tlsalert.parse_alert_record(record) == (2, 40)
    assert tlsalert.parse_alert_record(tlsalert.alert_record(70)) == (2, 70)
    assert tlsalert.alert_record(70).hex() == "15030300020246"
    assert tlsalert.parse_alert_record(record[:-1]) is None
    assert tlsalert.parse_alert_record(b"\x17" + record[1:]) is None


def test_cli_alert_numbers_match_the_matrix() -> None:
    for cell, expected in (("tls13_suite_mismatch", 40), ("tls13_sigalg_mismatch", 40),
                           ("tls12_cipher_mismatch", 40), ("tls12_version_mismatch", 70)):
        row = CLI["summary"][cell]
        assert row["alert_number"] == expected
        assert row["alert_number_consistent"] is True
        assert row["alert_name"] == tlsalert.ALERTS[expected]


def test_classify_returns_none_for_non_tls_and_base_exceptions() -> None:
    assert tlsalert.classify(ValueError("boom")) is None
    assert tlsalert.classify(OSError("connection reset")) is None


def test_try_call_passes_base_exceptions_through() -> None:
    def cancelled() -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        tlsalert.try_call(cancelled)

    class Cancelled(BaseException):
        pass

    def task_cancelled() -> None:
        raise Cancelled

    with pytest.raises(Cancelled):
        tlsalert.try_call(task_cancelled)


def test_try_call_reraises_unclassified_exceptions() -> None:
    def broken() -> None:
        raise ValueError("not a TLS failure")

    with pytest.raises(ValueError):
        tlsalert.try_call(broken)


def test_try_call_returns_a_failure_for_a_tls_exception() -> None:
    def fail() -> None:
        raise FakeSSLError("SSLV3_ALERT_HANDSHAKE_FAILURE")

    value, failure = tlsalert.try_call(fail)
    assert value is None
    assert failure is not None and failure.alert == 40
    assert tlsalert.try_call(lambda: 7) == (7, None)


def test_live_cipher_mismatch_and_server_reason() -> None:
    from ssl import TLSVersion as TV
    server = tlsharness.server_ctx(max_version=TV.TLSv1_2, ciphers="ECDHE-RSA-AES128-GCM-SHA256")
    client = tlsharness.client_ctx(max_version=TV.TLSv1_2, ciphers="AES256-SHA")
    run = tlsharness.run_tls(server=server, client=client)
    client_failure = tlsalert.classify(FakeSSLError(run["client_exc"]["reason"],
                                                    run["client_exc"]["message"]))
    assert client_failure is not None and client_failure.alert == 40
    assert client_failure.cause == "negotiation"
    assert client_failure.checks
    server_failure = tlsalert.classify(FakeSSLError(run["server_exc"]["reason"],
                                                    run["server_exc"]["message"]), role="server")
    assert server_failure is not None and server_failure.cause == "cipher-suite"
    assert run["tap"]["alert"]["description"] == 40


def test_live_tls13_client_certificate_required_is_post_handshake() -> None:
    server = tlsharness.server_ctx(verify=True)
    client = tlsharness.client_ctx()
    run = tlsharness.run_tls(server=server, client=client)
    assert run.get("client_handshake") == "ok"
    assert "client_after" in run
    failure = tlsalert.classify(FakeSSLError(run["client_after"]["reason"],
                                             run["client_after"]["message"]), phase="read")
    assert failure is not None
    assert failure.alert == 116 and failure.post_handshake is True
    assert failure.cause == "client-certificate-missing"
    assert run["tap"].get("alert") is None


def test_live_unknown_ca_on_tls12() -> None:
    from ssl import TLSVersion as TV
    server = tlsharness.server_ctx(max_version=TV.TLSv1_2, verify=True)
    client = tlsharness.client_ctx(max_version=TV.TLSv1_2, cert_other_ca=True)
    run = tlsharness.run_tls(server=server, client=client)
    failure = tlsalert.classify(FakeSSLError(run["client_exc"]["reason"],
                                             run["client_exc"]["message"]))
    assert failure is not None and failure.alert == 48
    assert failure.cause == "client-certificate-trust"
    assert run["tap"]["alert"]["description"] == 48


class ReasonWithNonText(Exception):
    """An exception whose reason attribute is not text, as urllib.error.URLError can be."""

    def __init__(self) -> None:
        super().__init__("wrapped")
        self.reason = OSError("connection refused")


@pytest.mark.parametrize("number,name", sorted(tlsalert.ALERTS.items()))
def test_every_alert_mnemonic_round_trips(number: int, name: str) -> None:
    """Every alert name in the table maps back to its number under every prefix."""
    for prefix in ("SSLV3_ALERT_", "TLSV1_ALERT_", "TLSV13_ALERT_",
                   "SSLV3_", "TLSV1_", "TLSV13_"):
        assert tlsalert.alert_from_reason(prefix + name.upper()) == number
    failure = tlsalert.classify(FakeSSLError("TLSV1_ALERT_" + name.upper()))
    assert failure is not None
    assert failure.alert == number
    assert failure.alert_name == name
    assert failure.cause == tlsalert.CAUSE_BY_ALERT.get(number, "other")
    assert failure.side == "peer"


def test_alert_from_reason_rejects_non_text_and_unnamed_prefixes() -> None:
    assert tlsalert.alert_from_reason(42) is None
    assert tlsalert.alert_from_reason(["SSLV3_ALERT_HANDSHAKE_FAILURE"]) is None
    assert tlsalert.alert_from_reason("") is None
    assert tlsalert.alert_from_reason("   ") is None
    assert tlsalert.alert_from_reason("SSLV3_ALERT_") is None
    assert tlsalert.alert_from_reason("SSLV3_ALERT_NOT_AN_ALERT") is None
    assert tlsalert.alert_from_reason("  sslv3_alert_handshake_failure ") == 40


def test_classify_ignores_an_exception_whose_reason_is_not_text() -> None:
    assert tlsalert.classify(ReasonWithNonText()) is None


def test_try_call_reraises_a_non_text_reason_exception_untouched() -> None:
    def fail() -> None:
        raise ReasonWithNonText()

    with pytest.raises(ReasonWithNonText):
        tlsalert.try_call(fail)


def test_classify_and_try_call_reject_unknown_role_or_phase() -> None:
    error = FakeSSLError("SSLV3_ALERT_HANDSHAKE_FAILURE")
    with pytest.raises(ValueError):
        tlsalert.classify(error, role="peer")
    with pytest.raises(ValueError):
        tlsalert.classify(error, phase="connect")
    with pytest.raises(ValueError):
        tlsalert.try_call(lambda: 7, role="peer")
    with pytest.raises(ValueError):
        tlsalert.try_call(lambda: 7, phase="connect")
    assert tlsalert.classify(error, role="server") is not None
    assert tlsalert.classify(error, phase="read") is not None


def test_alert_record_boundaries() -> None:
    assert tlsalert.alert_record(0).hex() == "15030300020200"
    assert tlsalert.alert_record(255).hex() == "150303000202ff"
    assert tlsalert.alert_record(40, level=1).hex() == "15030300020128"
    for bad in (-1, 256):
        with pytest.raises(ValueError):
            tlsalert.alert_record(bad)
    with pytest.raises(ValueError):
        tlsalert.alert_record(40, level=256)
    with pytest.raises(ValueError):
        tlsalert.alert_record(40, level=-1)


def test_parse_alert_record_boundaries() -> None:
    assert tlsalert.parse_alert_record(tlsalert.alert_record(42, level=1)) == (1, 42)
    base = tlsalert.alert_record(40)
    assert tlsalert.parse_alert_record(b"") is None
    assert tlsalert.parse_alert_record(base[:6]) is None
    assert tlsalert.parse_alert_record(base + b"\x00") is None
    assert tlsalert.parse_alert_record(bytes([22]) + base[1:]) is None
    assert tlsalert.parse_alert_record(base[:3] + b"\x00\x03" + base[5:]) is None
    assert tlsalert.parse_alert_record(b"\x15\x03\x01\x00\x02\x02\x28") == (2, 40)


def test_alert_name_and_unexpected_eof_cause() -> None:
    assert tlsalert.alert_name(None) == "none"
    assert tlsalert.alert_name(0) == "close_notify"
    assert tlsalert.alert_name(999) == "unknown"
    failure = tlsalert.classify(FakeSSLError("UNEXPECTED_EOF_WHILE_READING"))
    assert failure is not None
    assert failure.alert is None and failure.alert_name is None
    assert failure.cause == "unexpected-eof"
    assert failure.side == "local"
    assert len(failure.checks) == 2
    server_failure = tlsalert.classify(FakeSSLError("UNEXPECTED_EOF_WHILE_READING"),
                                       role="server")
    assert server_failure is not None and server_failure.cause == "unexpected-eof"


def test_alert_zero_close_notify_is_an_alert_for_both_roles() -> None:
    """Alert 0 is a defined description, so the server branch must test 'is not None'."""
    for prefix in ("SSLV3_ALERT_", "TLSV1_ALERT_", "TLSV13_ALERT_"):
        server_failure = tlsalert.classify(FakeSSLError(prefix + "CLOSE_NOTIFY"), role="server")
        assert server_failure is not None
        assert server_failure.alert == 0
        assert server_failure.alert_name == "close_notify"
        assert server_failure.side == "peer"
        assert server_failure.cause == "other"
    client_failure = tlsalert.classify(FakeSSLError("SSLV3_ALERT_CLOSE_NOTIFY"), phase="read")
    assert client_failure is not None
    assert client_failure.alert == 0 and client_failure.alert_name == "close_notify"
    assert client_failure.side == "peer" and client_failure.post_handshake is True


def test_live_eof_at_handshake_is_unexpected_eof() -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def close_on_accept() -> None:
        conn, _ = listener.accept()
        conn.close()
        listener.close()

    thread = threading.Thread(target=close_on_accept, daemon=True)
    thread.start()
    raw = socket.create_connection(("127.0.0.1", port), timeout=5)
    ctx = tlsharness.client_ctx()
    try:
        with pytest.raises(ssl.SSLEOFError) as caught:
            ctx.wrap_socket(raw, server_hostname="localhost")
    finally:
        raw.close()
        thread.join(timeout=5)
    failure = tlsalert.classify(caught.value)
    assert failure is not None
    assert failure.reason == "UNEXPECTED_EOF_WHILE_READING"
    assert failure.alert is None
    assert failure.cause == "unexpected-eof"


def test_live_eof_after_handshake_with_suppress_off() -> None:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]

    def serve() -> None:
        conn, _ = listener.accept()
        conn.settimeout(5)
        try:
            server_ctx = tlsharness.server_ctx()
            tls = server_ctx.wrap_socket(conn, server_side=True)
            tls.recv(16)
            raw_fd = tls.detach()
            socket.socket(fileno=raw_fd).close()
        finally:
            listener.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    raw = socket.create_connection(("127.0.0.1", port), timeout=5)
    ctx = tlsharness.client_ctx()
    tls = ctx.wrap_socket(raw, server_hostname="localhost", suppress_ragged_eofs=False)
    try:
        tls.sendall(b"ping")
        with pytest.raises(ssl.SSLEOFError) as caught:
            tls.recv(16)
    finally:
        try:
            tls.close()
        except OSError:
            pass
        thread.join(timeout=5)
    failure = tlsalert.classify(caught.value, phase="read")
    assert failure is not None
    assert failure.reason == "UNEXPECTED_EOF_WHILE_READING"
    assert failure.alert is None
    assert failure.cause == "unexpected-eof"
    assert failure.phase == "read"
    assert failure.post_handshake is False


def test_live_tls13_client_alert_is_plaintext_under_default_middlebox_compat() -> None:
    server = tlsharness.server_ctx()
    client = tlsharness.client_ctx()
    assert client.options & ssl.OP_ENABLE_MIDDLEBOX_COMPAT
    run = tlsharness.run_tls(server=server, client=client, server_hostname="wrong.example")
    assert run["client_exc"]["reason"] == "CERTIFICATE_VERIFY_FAILED"
    assert run["tap"]["client_alert"]["hex"] == "1503030002022a"
    assert run["tap"]["client_alert"]["record_length"] == 7
    failure = tlsalert.classify(FakeSSLError(run["client_exc"]["reason"],
                                             run["client_exc"]["message"]))
    assert failure is not None and failure.cause == "server-certificate-rejected"
