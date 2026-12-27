"""sandbox/wvn.py: record_header, from_text, gate, explain and the CLI."""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys

import wvn

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"

WRONG = "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
HTTP_REQ = "[SSL: HTTP_REQUEST] http request (_ssl.c:1011)"
PROXY = "[SSL: HTTPS_PROXY_REQUEST] https proxy request (_ssl.c:1011)"
EOF_MSG = "[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol (_ssl.c:1011)"
ALERT70 = "[SSL: TLSV1_ALERT_PROTOCOL_VERSION] tlsv1 alert protocol version (_ssl.c:1011)"
ALERT40 = "[SSL: SSLV3_ALERT_HANDSHAKE_FAILURE] ssl/tls alert handshake failure (_ssl.c:1011)"
UNEXPECTED = "[SSL: UNEXPECTED_MESSAGE] unexpected message (_ssl.c:1011)"
TIMEOUT_MSG = "_ssl.c:994: The handshake operation timed out"


def test_constants():
    assert len(wvn.CONTENT_TYPES) == 4
    assert wvn.CONTENT_TYPES[22] == "handshake" and wvn.CONTENT_TYPES[21] == "alert"
    assert len(wvn.RECORD_VERSIONS) == 5 and len(wvn.HTTP_PREFIXES) == 8
    assert wvn.HTTP_PREFIXES == ("GET ", "POST ", "HEAD ", "PATCH", "OPTIO", "DELET", "TRACE", "PUT ")
    assert wvn.PROXY_PREFIX == "CONNE"
    assert len(wvn.GATES) == 10 and len(wvn.SAMPLES) == 4
    assert "record-layer-failure" in wvn.GATES


def test_from_text_and_reason_of():
    exc = wvn.from_text(WRONG)
    assert isinstance(exc, ssl_error())
    assert exc.reason == "WRONG_VERSION_NUMBER" and exc.library == "SSL"
    assert exc.errno == 1 and exc.code_line == 1011
    assert wvn.reason_of(exc) == "WRONG_VERSION_NUMBER"
    assert wvn.reason_of(TimeoutError(TIMEOUT_MSG)) == "HANDSHAKE_TIMEOUT"
    assert wvn.reason_of(asyncio.CancelledError()) is None
    try:
        wvn.from_text("hello")
    except ValueError as bad:
        assert "not an [SSL: REASON] message" in str(bad)
    else:
        raise AssertionError("a line without [SSL: REASON] must raise ValueError")


def test_from_text_prefixed_log_lines():
    prefixed = wvn.from_text("ssl.SSLError: " + WRONG)
    assert isinstance(prefixed, ssl_error())
    assert prefixed.reason == "WRONG_VERSION_NUMBER" and prefixed.library == "SSL"
    assert prefixed.errno == 1 and prefixed.code_line == 1011
    assert str(prefixed) == WRONG
    assert wvn.reason_of(prefixed) == "WRONG_VERSION_NUMBER"
    prefixed_layer = wvn.from_text("ssl.SSLError: [SSL] record layer failure (_ssl.c:1011)")
    assert isinstance(prefixed_layer, ssl_error())
    assert prefixed_layer.reason is None and prefixed_layer.library == "SSL"
    assert prefixed_layer.code_line == 1011
    assert str(prefixed_layer) == "[SSL] record layer failure (_ssl.c:1011)"
    assert wvn.reason_of(prefixed_layer) == "RECORD_LAYER_FAILURE"
    assert wvn.gate(prefixed_layer, b"\x16\x03\x03\x00\x04") == "record-layer-failure"


def test_record_layer_failure_message():
    layer = "[SSL] record layer failure (_ssl.c:1011)"
    exc = wvn.from_text(layer)
    assert isinstance(exc, ssl_error())
    assert exc.reason is None and exc.library == "SSL" and exc.code_line == 1011
    assert wvn.reason_of(exc) == "RECORD_LAYER_FAILURE"
    assert wvn.gate(exc) == "record-layer-failure"
    assert wvn.gate(exc, b"\x16\x03\x03\x00\x04") == "record-layer-failure"
    record = wvn.explain(exc, b"\x16\x03\x03\x00\x04")
    assert record["gate"] == "record-layer-failure"
    assert record["reason"] == "RECORD_LAYER_FAILURE" and record["errno"] == 1
    assert "valid TLS framing (0x0303)" in record["action"]
    assert "0A00010B" in record["action"] and "0A000139" in record["action"]
    plain = wvn.explain(exc, b"HTTP/")
    assert plain["gate"] == "record-layer-failure"
    assert "valid TLS framing" not in plain["action"]


def ssl_error():
    import ssl
    return ssl.SSLError


def test_record_header():
    header = wvn.record_header(b"HTTP/")
    assert header == {"enough": True, "type_byte": 72, "type": "unknown(72)", "version": "0x5454",
                      "version_major": 84, "version_name": "unknown", "length": 0x502F}
    record = wvn.record_header(b"\x16\x03\x03\x00\x05hello")
    assert record["type"] == "handshake" and record["version"] == "0x0303"
    assert record["version_name"] == "TLS 1.2" and record["length"] == 5
    assert wvn.record_header(b"\x16\x03\x01\x00\x05")["version_name"] == "TLS 1.0"
    assert wvn.record_header(b"\x16\x02\x00\x00\x05")["version_major"] == 2
    assert wvn.record_header(b"HTTP") == {"enough": False, "bytes": 4}
    assert wvn.record_header(b"") == {"enough": False, "bytes": 0}


def test_parse_hex():
    assert wvn.parse_hex("48 54 54 50 2f") == b"HTTP/"
    assert wvn.parse_hex("48:54:54:50:2f") == b"HTTP/"
    assert wvn.parse_hex("485454502f") == b"HTTP/"
    assert wvn.parse_hex("") == b""


def test_gate_labels():
    wrong = wvn.from_text(WRONG)
    assert wvn.gate(wrong, b"HTTP/") == "plain-text-port"
    assert wvn.gate(wrong, b"SSH-2") == "plain-text-port"
    assert wvn.gate(wrong, b"\x16\x03\x03\x00\x05") == "unexpected-message"
    assert wvn.gate(wrong) == "plain-text-port"
    assert wvn.gate(wvn.from_text(HTTP_REQ), b"GET /") == "http-request"
    assert wvn.gate(wvn.from_text(PROXY), b"CONNE") == "https-proxy-request"
    assert wvn.gate(wvn.from_text(EOF_MSG), b"HTTP") == "unexpected-eof"
    assert wvn.gate(TimeoutError(TIMEOUT_MSG)) == "handshake-timeout"
    assert wvn.gate(wvn.from_text(ALERT70)) == "alert-protocol-version"
    assert wvn.gate(wvn.from_text(ALERT40)) == "alert-handshake-failure"
    assert wvn.gate(wvn.from_text(UNEXPECTED), b"\x16\x03\x03\x00\x05") == "unexpected-message"
    assert wvn.gate(ConnectionRefusedError(111, "Connection refused")) == "other"
    assert wvn.gate(asyncio.CancelledError()) == "other"


def test_explain():
    record = wvn.explain(wvn.from_text(WRONG), b"HTTP/")
    assert record["gate"] == "plain-text-port"
    assert record["reason"] == "WRONG_VERSION_NUMBER" and record["library"] == "SSL"
    assert record["errno"] == 1 and record["class"] == "SSLError"
    assert "answered with HTTP" in record["action"]
    assert record["header"]["version"] == "0x5454" and record["first_bytes"] == "HTTP/"
    plain = wvn.explain(wvn.from_text(WRONG), b"SSH-2")
    assert "not HTTP and not a 0x03 TLS record" in plain["action"]
    assert "http://" not in plain["action"]
    assert "own client" in plain["action"]
    zero = wvn.explain(wvn.from_text(WRONG), b"\x00\x00\x00\x00\x00")
    assert zero["gate"] == "plain-text-port" and "http://" not in zero["action"]
    assert "answered with HTTP" in wvn.explain(wvn.from_text(WRONG), b"HTTP/")["action"]
    bare = wvn.explain(wvn.from_text(WRONG))
    assert bare["gate"] == "plain-text-port" and "http://" not in bare["action"]
    valid = wvn.explain(wvn.from_text(WRONG), b"\x16\x03\x03\x00\x05")
    assert valid["gate"] == "unexpected-message"
    assert "valid TLS framing" in valid["action"]
    shorter = wvn.explain(wvn.from_text(EOF_MSG), b"HTTP")
    assert shorter["gate"] == "unexpected-eof" and shorter["header"]["enough"] is False
    timeout = wvn.explain(TimeoutError(TIMEOUT_MSG))
    assert timeout["gate"] == "handshake-timeout" and timeout["reason"] == "HANDSHAKE_TIMEOUT"
    assert timeout["errno"] is None
    cancelled = wvn.explain(asyncio.CancelledError())
    assert cancelled["gate"] == "other"


def test_curl_and_s_client_error_lines():
    clients = json.loads((ROOT / "results" / "03_clients.json").read_text(encoding="utf-8"))
    curl_line = clients["cells"]["curl_cli"]["stderr"]
    s_client_line = clients["cells"]["openssl_s_client"]["raw_error_line"]
    assert "error:0A00010B" in curl_line and "wrong version number" in curl_line
    for line in (curl_line, s_client_line):
        exc = wvn.from_text(line)
        assert isinstance(exc, ssl_error())
        assert exc.reason == "WRONG_VERSION_NUMBER" and exc.library == "SSL"
        assert exc.code_line is None and exc.errno is None
        assert exc.openssl_code == "0A00010B"
        assert str(exc) == line
        assert wvn.reason_of(exc) == "WRONG_VERSION_NUMBER"
        record = wvn.explain(exc, b"HTTP/")
        assert record["gate"] == "plain-text-port" and record["errno"] is None
        assert "answered with HTTP" in record["action"]
        assert wvn.gate(exc, b"SSH-2") == "plain-text-port"
        assert wvn.gate(exc, b"\x16\x03\x03\x00\x05") == "unexpected-message"
    assert wvn.reason_of(RuntimeError(curl_line)) == "WRONG_VERSION_NUMBER"
    assert wvn.reason_of(RuntimeError(
        "curl: (35) TLS connect error: error:0A000086:SSL routines::wrong version number")) \
        == "WRONG_VERSION_NUMBER"
    try:
        wvn.from_text("curl: (35) TLS connect error: error:0A000086:SSL routines::"
                      "certificate verify failed")
    except ValueError:
        pass
    else:
        raise AssertionError("a curl line for another reason must raise ValueError")


def test_cli_curl_line():
    clients = json.loads((ROOT / "results" / "03_clients.json").read_text(encoding="utf-8"))
    curl_line = clients["cells"]["curl_cli"]["stderr"]
    done = subprocess.run([sys.executable, "wvn.py", "--text", curl_line, "--hex", "48 54 54 50 2f"],
                          cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    assert done.stdout.startswith("WRONG_VERSION_NUMBER: gate plain-text-port - the peer answered "
                                  "with HTTP")
    as_json = subprocess.run([sys.executable, "wvn.py", "--json", "--text", curl_line], cwd=SANDBOX,
                             capture_output=True, text=True, timeout=30)
    assert as_json.returncode == 0, as_json.stderr
    payload = json.loads(as_json.stdout)
    assert payload["gate"] == "plain-text-port" and payload["errno"] is None
    assert payload["message"] == curl_line and payload["reason"] == "WRONG_VERSION_NUMBER"


def test_cli():
    plain = subprocess.run([sys.executable, "wvn.py"], cwd=SANDBOX, capture_output=True,
                           text=True, timeout=30)
    assert plain.returncode == 0
    assert plain.stdout.strip().splitlines() == [
        "WRONG_VERSION_NUMBER: gate plain-text-port",
        "HTTP_REQUEST: gate http-request",
        "HTTPS_PROXY_REQUEST: gate https-proxy-request",
        "UNEXPECTED_EOF_WHILE_READING: gate unexpected-eof",
    ]
    answer = subprocess.run([sys.executable, "wvn.py", "--text", WRONG, "--hex", "48 54 54 50 2f"],
                            cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    assert answer.returncode == 0
    assert answer.stdout.startswith("WRONG_VERSION_NUMBER: gate plain-text-port - the peer "
                                    "answered with HTTP")
    as_json = subprocess.run([sys.executable, "wvn.py", "--json", "--text", WRONG,
                              "--hex", "485454502f"], cwd=SANDBOX, capture_output=True,
                             text=True, timeout=30)
    payload = json.loads(as_json.stdout)
    assert payload["gate"] == "plain-text-port" and payload["header"]["length"] == 0x502F
    assert payload["first_bytes"] == "HTTP/"
    timeout = subprocess.run([sys.executable, "wvn.py", "--text", TIMEOUT_MSG], cwd=SANDBOX,
                             capture_output=True, text=True, timeout=30)
    assert timeout.stdout.startswith("HANDSHAKE_TIMEOUT: gate handshake-timeout")
    layer = subprocess.run([sys.executable, "wvn.py", "--text",
                            "[SSL] record layer failure (_ssl.c:1011)",
                            "--hex", "16 03 03 00 04"], cwd=SANDBOX, capture_output=True,
                           text=True, timeout=30)
    assert layer.returncode == 0, layer.stderr
    assert layer.stdout.startswith("RECORD_LAYER_FAILURE: gate record-layer-failure")
    assert "valid TLS framing (0x0303)" in layer.stdout
    prefixed = subprocess.run([sys.executable, "wvn.py", "--text", "ssl.SSLError: " + WRONG,
                               "--hex", "48 54 54 50 2f"], cwd=SANDBOX, capture_output=True,
                              text=True, timeout=30)
    assert prefixed.returncode == 0, prefixed.stderr
    assert prefixed.stdout.startswith("WRONG_VERSION_NUMBER: gate plain-text-port - the peer "
                                      "answered with HTTP")
    ssh = subprocess.run([sys.executable, "wvn.py", "--text", WRONG, "--hex", "53 53 48 2d 32"],
                         cwd=SANDBOX, capture_output=True, text=True, timeout=30)
    assert ssh.returncode == 0 and "not HTTP and not a 0x03 TLS record" in ssh.stdout
    assert "http://" not in ssh.stdout
