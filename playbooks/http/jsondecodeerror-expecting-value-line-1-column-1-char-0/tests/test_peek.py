"""peek(r) prints the response object it is given: no new request, even for a failure."""
from __future__ import annotations

import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
PEEK = ROOT / "sandbox" / "peek.py"


def load_peek():
    namespace = {"__name__": "peek"}
    exec(compile(PEEK.read_text(encoding="utf-8"), str(PEEK), "exec"), namespace)
    return namespace["peek"]


class Response:
    def __init__(self, status_code, content_type, content):
        self.status_code = status_code
        self.headers = {"content-type": content_type}
        self.content = content


def test_peek_prints_the_response_it_is_given(capsys):
    peek = load_peek()
    body = b"<!DOCTYPE html>" + b"x" * 200
    peek(Response(502, "text/html", body))
    out = capsys.readouterr().out.splitlines()
    assert out[0] == f"502 text/html {len(body)} bytes"
    assert out[1] == repr(body[:100])
    source = PEEK.read_text(encoding="utf-8")
    assert "def peek(r)" in source
    assert "import requests" not in source and "requests.get" not in source
    assert "def peek(url)" not in source
