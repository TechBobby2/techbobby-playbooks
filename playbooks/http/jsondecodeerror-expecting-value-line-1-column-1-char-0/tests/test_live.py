"""A live re-run of five recorded boundaries against a freshly started HTTP server."""
from __future__ import annotations

import http.server
import json
import threading

import httpx
import pytest
import requests

RESPONSES = {
    "html_502": (502, "text/html",
                 b"<!DOCTYPE html><html><head><title>502 Bad Gateway</title></head>"
                 b"<body><h1>502 Bad Gateway</h1></body></html>"),
    "bom_json": (200, "application/json", '{"ok": true}'.encode("utf-8-sig")),
    "latin1_json": (200, "application/json; charset=latin-1",
                    '{"city": "café"}'.encode("latin-1")),
    "utf16_json": (200, "application/json", '{"ok": true}'.encode("utf-16")),
    "empty_200": (200, "application/json", b""),
}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        code, content_type, body = RESPONSES[self.path.lstrip("/")]
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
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


def test_html_502_is_expecting_value_at_char_zero(base_url):
    with pytest.raises(json.JSONDecodeError) as caught:
        httpx.get(f"{base_url}/html_502", timeout=10).json()
    exc = caught.value
    assert (exc.msg, exc.lineno, exc.colno, exc.pos) == ("Expecting value", 1, 1, 0)


def test_requests_refuses_a_bom_that_httpx_parses(base_url):
    assert httpx.get(f"{base_url}/bom_json", timeout=10).json() == {"ok": True}
    with pytest.raises(json.JSONDecodeError) as caught:
        requests.get(f"{base_url}/bom_json", timeout=10).json()
    assert caught.value.msg.startswith("Unexpected UTF-8 BOM")


def test_httpx_fails_on_latin1_that_requests_parses(base_url):
    assert requests.get(f"{base_url}/latin1_json", timeout=10).json() == {"city": "café"}
    with pytest.raises(UnicodeDecodeError):
        httpx.get(f"{base_url}/latin1_json", timeout=10).json()


def test_httpx_detects_utf16_that_requests_misses(base_url):
    assert httpx.get(f"{base_url}/utf16_json", timeout=10).json() == {"ok": True}
    with pytest.raises(json.JSONDecodeError) as caught:
        requests.get(f"{base_url}/utf16_json", timeout=10).json()
    assert caught.value.msg == "Expecting value" and caught.value.pos == 0


def test_empty_body_is_expecting_value(base_url):
    with pytest.raises(json.JSONDecodeError) as caught:
        httpx.get(f"{base_url}/empty_200", timeout=10).json()
    assert caught.value.pos == 0
