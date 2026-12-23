"""The quick-fix snippet: logs the body with describe() and re-raises."""
from __future__ import annotations

import http.server
import json
import pathlib
import threading

import pytest
import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
QUICKFIX = ROOT / "sandbox" / "quickfix.py"

RESPONSES = {
    "html_502": (502, "text/html",
                 b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head>"
                 b"<body><h1>502 Bad Gateway</h1></body></html>"),
    "bom_json": (200, "application/json", '{"ok": true}'.encode("utf-8-sig")),
    "utf16_json": (200, "application/json", '{"ok": true}'.encode("utf-16")),
    "latin1_json": (200, "application/json; charset=latin-1",
                    '{"city": "café"}'.encode("latin-1")),
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        code, content_type, body = RESPONSES[self.path.lstrip("/")]
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture(scope="module")
def base_url():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


class FakeLog:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def warning(self, fmt: str, *args) -> None:
        self.calls.append((fmt, args))


class FakeResponse:
    def __init__(self, content: bytes, status: int, content_type: str, error: Exception) -> None:
        self.content = content
        self.status_code = status
        self.headers = {"content-type": content_type}
        self._error = error

    def json(self):
        raise self._error


def load_quickfix():
    namespace = {"__name__": "quickfix"}
    exec(compile(QUICKFIX.read_text(encoding="utf-8"), str(QUICKFIX), "exec"), namespace)
    return namespace["load_json"]


def run(response, log):
    load_json = load_quickfix()
    try:
        load_json(response, log)
    except Exception as exc:  # noqa: BLE001 - the snippet re-raises
        return exc
    raise AssertionError("the snippet did not raise")


def test_quickfix_imports_describe_from_jsonfail():
    source = QUICKFIX.read_text(encoding="utf-8")
    assert "from jsonfail import describe" in source
    assert "except ValueError as exc" in source
    assert "error=exc" in source
    compile(source, str(QUICKFIX), "exec")


def test_quickfix_logs_the_html_502_body_and_reraises():
    html = RESPONSES["html_502"][2]
    try:
        json.loads(html)
    except json.JSONDecodeError as exc:
        error = exc
    log = FakeLog()
    response = FakeResponse(html, 502, "text/html", error)
    raised = run(response, log)
    assert raised is error
    assert len(log.calls) == 1
    fmt, args = log.calls[0]
    assert "response.json() failed" in fmt
    line = args[0]
    assert line.startswith("502 text/html | 108 bytes | html | Expecting value at line 1, "
                           "column 1 (char 0")
    assert "client raised JSONDecodeError: Expecting value" in line


def test_quickfix_logs_a_latin1_unicode_failure():
    body = '{"city": "café"}'.encode("latin-1")
    try:
        json.loads(body)
    except UnicodeDecodeError as exc:
        error = exc
    log = FakeLog()
    response = FakeResponse(body, 200, "application/json", error)
    raised = run(response, log)
    assert isinstance(raised, UnicodeDecodeError)
    assert "binary" in log.calls[0][1][0]
    assert "client raised UnicodeDecodeError" in log.calls[0][1][0]


def test_quickfix_bom_and_utf16_never_log_valid_json(base_url):
    """requests raises on the decoded text while the bytes parse: the line must name
    the exception and the bytes parse, never call the response valid JSON."""
    load_json = load_quickfix()
    for name, needle in (("bom_json", "Unexpected UTF-8 BOM"), ("utf16_json", "Expecting value")):
        response = requests.get(f"{base_url}/{name}", timeout=10)
        log = FakeLog()
        with pytest.raises(ValueError) as caught:
            load_json(response, log)
        assert isinstance(caught.value, requests.exceptions.JSONDecodeError)
        fmt, args = log.calls[0]
        assert "response.json() failed" in fmt
        line = args[0]
        assert "valid JSON" not in line, line
        assert "client raised JSONDecodeError: " + needle in line, line
        assert "bytes parse: {'ok': True}" in line, line
        assert " | bom | " in line or " | text | " in line, line
