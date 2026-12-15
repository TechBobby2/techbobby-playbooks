"""The origin writes what each ending says it writes, and nothing else."""
from __future__ import annotations

import pathlib
import sys

import pytest

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "sandbox"))

from truncserver import ENDINGS, Origin, payload  # noqa: E402


def test_every_ending_has_a_payload():
    for ending in ENDINGS.values():
        body = payload(ending)
        assert body.startswith(b"HTTP/1."), ending.name
        head, _, rest = body.partition(b"\r\n\r\n")
        assert rest, ending.name
        if ending.framing == "length":
            assert f"Content-Length: {ending.declared}".encode() in head
            assert len(rest) == ending.delivered
        if ending.framing in {"chunked", "bad"}:
            assert b"Transfer-Encoding: chunked" in head
        if ending.closing == "rst":
            assert ending.name.endswith("rst")


def test_chunked_bodies_end_where_they_say():
    complete = payload(ENDINGS["chunk_ok"]).split(b"\r\n\r\n", 1)[1]
    assert complete.endswith(b"0\r\n\r\n")
    cut = payload(ENDINGS["chunk_mid_fin"]).split(b"\r\n\r\n", 1)[1]
    assert cut.startswith(b"1f4\r\n")
    assert len(cut) == 5 + 200
    premature = payload(ENDINGS["chunk_no_last_fin"]).split(b"\r\n\r\n", 1)[1]
    assert complete.startswith(premature)
    assert not premature.endswith(b"0\r\n\r\n")


def test_gzip_body_really_is_cut():
    import gzip
    body = payload(ENDINGS["gz_short"]).split(b"\r\n\r\n", 1)[1]
    assert len(body) == 100
    with pytest.raises((EOFError, OSError, gzip.BadGzipFile)):
        gzip.decompress(body)


@pytest.mark.parametrize("name", ["cl_exact", "chunk_ok", "close_ok"])
def test_controls_deliver_the_whole_body(name):
    with Origin() as origin:
        import http.client
        connection = http.client.HTTPConnection("127.0.0.1", origin.port, timeout=2.0)
        connection.request("GET", f"/s/{name}")
        body = connection.getresponse().read()
        connection.close()
    assert len(body) == 400 if name == "close_ok" else len(body) == ENDINGS[name].delivered


def test_origin_records_each_request():
    with Origin() as origin:
        import http.client
        connection = http.client.HTTPConnection("127.0.0.1", origin.port, timeout=2.0)
        connection.request("GET", "/s/cl_exact")
        connection.getresponse().read()
        connection.close()
    assert [row.method for row in origin.arrivals] == ["GET"]
    assert origin.arrivals[0].target == "/s/cl_exact"
