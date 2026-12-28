"""A live re-run of a few recorded cells on the host that runs the tests.

The recorded numbers come from one host (requests 2.34.2, CPython 3.12.16). Here the
assertions are the rules the article states: requests follows 30 redirects and raises at the
31st, urllib stops at 10 and at a two-URL loop after 9 requests, 301/302/303 turn a POST into
a GET while 307/308 keep it, and requests strips Authorization on another port while urllib
sends it everywhere. The clients are the pinned requirements; no browser is started.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

import pytest
import requests

import hopscope
import lab


def _serve():
    server, port = lab.serve("live")
    return server, f"http://127.0.0.1:{port}"


def test_requests_cap_live():
    server, base = _serve()
    try:
        session = requests.Session()
        assert session.max_redirects == 30
        ok = session.get(f"{base}/hop/30", timeout=15)
        assert ok.status_code == 200 and ok.text.strip() == "OK hop=0"
        with pytest.raises(requests.exceptions.TooManyRedirects) as caught:
            session.get(f"{base}/hop/31", timeout=15)
        message = str(caught.value)
        assert message == "Exceeded 30 redirects."
        assert hopscope.classify(message) == "requests"
        parsed = hopscope.parse_error(message)
        assert parsed["limit"] == 30 and parsed["largest_chain"] == 30
        assert hopscope.explain(message, 31)["gate"] == "over-cap"
        assert hopscope.explain(message, 30)["gate"] == "within"
    finally:
        server.shutdown()


def test_requests_custom_limit_live():
    server, base = _serve()
    try:
        session = requests.Session()
        session.max_redirects = 5
        assert session.get(f"{base}/hop/5", timeout=15).status_code == 200
        with pytest.raises(requests.exceptions.TooManyRedirects) as caught:
            session.get(f"{base}/hop/6", timeout=15)
        message = str(caught.value)
        assert message == "Exceeded 5 redirects."
        assert hopscope.parse_error(message)["limit"] == 5
        assert hopscope.explain(message, 6)["gate"] == "over-cap"
        assert hopscope.explain(message, 5)["gate"] == "within"
    finally:
        server.shutdown()


def test_urllib_cap_live():
    server, base = _serve()
    try:
        with urllib.request.urlopen(f"{base}/hop/10", timeout=15) as response:
            assert response.status == 200 and response.read().strip() == b"OK hop=0"
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"{base}/hop/11", timeout=15)
        assert caught.value.code == 302
        reason = str(caught.value.reason)
        assert "infinite loop" in reason
        text = f"urllib.error.HTTPError: HTTP Error {caught.value.code}: {reason}"
        assert hopscope.classify(text) == "urllib"
        assert hopscope.parse_error(text)["limit"] == 10
    finally:
        server.shutdown()


def test_urllib_two_url_loop_live():
    server, base = _serve()
    try:
        lab.reset()
        with pytest.raises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(f"{base}/loop/a", timeout=15)
        assert "infinite loop" in str(caught.value.reason)
        hits = [row for row in lab.EXTRA if row["path"].startswith("/loop/")]
        assert len(hits) == 9
        assert [row["path"] for row in hits] == ["/loop/a", "/loop/b"] * 4 + ["/loop/a"]
    finally:
        server.shutdown()


def test_post_method_matrix_live():
    server, base = _serve()
    try:
        for code in (301, 302, 303, 307, 308):
            seen = requests.post(f"{base}/formpost/{code}/echo", data="a=1",
                                 timeout=15).json()
            assert seen["method"] == hopscope.next_method(code, "POST"), code
            assert seen["body"] == ("a=1" if hopscope.body_kept(code) else ""), code
            assert seen["method"] == ("POST" if code in (307, 308) else "GET"), code
    finally:
        server.shutdown()


def test_authorization_across_ports_live():
    first, port_a = lab.serve("liveA")
    second, port_b = lab.serve("liveB")
    try:
        same = requests.get(f"http://127.0.0.1:{port_a}/r/302/127.0.0.1:{port_a}/echo",
                            headers={"Authorization": "Bearer s"}, timeout=15).json()
        other = requests.get(f"http://127.0.0.1:{port_a}/r/302/127.0.0.1:{port_b}/echo",
                             headers={"Authorization": "Bearer s"}, timeout=15).json()
        assert same["authorization"] == "Bearer s"
        assert other["authorization"] is None
        request = urllib.request.Request(
            f"http://127.0.0.1:{port_a}/r/302/127.0.0.1:{port_b}/echo",
            headers={"Authorization": "Bearer s"})
        data = json.loads(urllib.request.urlopen(request, timeout=15).read())
        assert data["authorization"] == "Bearer s"
    finally:
        first.shutdown()
        second.shutdown()
