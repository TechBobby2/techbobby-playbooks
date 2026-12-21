"""A small live re-run of the matrix: the same six clients against the same raw server.

Five checks, one per family of the recorded table: a decoder error, a silent partial body,
a concatenated member, a chain aiohttp never decodes, and an encoding httpx passes through.
"""
from __future__ import annotations

import asyncio
import urllib.error
import urllib.request

import aiohttp
import pytest
import requests

import cells
import contentcodec
import clients
from server import WireServer

LIVE_CELLS = ("gzip_ok", "gzip_plain", "gzip_trunc_half", "gzip_multi_member",
              "gzip_double_list", "br_plain", "chunked_gzip_trunc_half", "head_gzip_ok",
              "not_modified_gzip")


@pytest.fixture(scope="module")
def wire():
    specs = cells.build()
    server = WireServer({name: specs[name] for name in LIVE_CELLS})
    port = server.start()
    yield server, f"http://127.0.0.1:{port}/c/"
    server.stop()


def test_requests_raises_contentdecodingerror_on_plain_body(wire):
    _server, base = wire
    with pytest.raises(requests.exceptions.ContentDecodingError) as caught:
        requests.get(f"{base}requests/gzip_plain", timeout=15)
    assert "incorrect header check" in str(caught.value)
    result = contentcodec.classify(caught.value)
    assert result["cause"] == "not_compressed"
    assert result["layer"] == "client decoder"


def test_aiohttp_payload_error_classifies_through_its_cause(wire):
    _server, base = wire

    async def go() -> bytes:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"{base}aiohttp/gzip_plain",
                                   timeout=aiohttp.ClientTimeout(total=15)) as response:
                return await response.read()

    with pytest.raises(aiohttp.ClientPayloadError) as caught:
        asyncio.run(go())
    result = contentcodec.classify(caught.value)
    assert result["cause"] == "not_compressed"


def test_truncated_body_returns_the_prefix_without_error(wire):
    _server, base = wire
    response = requests.get(f"{base}requests/gzip_trunc_half", timeout=15)
    assert response.status_code == 200
    assert len(response.content) == 40
    assert cells.PAYLOAD.startswith(response.content)
    outcome = clients.run("httpx", f"{base}httpx/gzip_trunc_half")
    assert outcome["ok"] is True and outcome["body_len"] == 40 and outcome["is_payload_prefix"]


def test_concatenated_members_differ_between_clients(wire):
    _server, base = wire
    u3 = clients.run("urllib3", f"{base}urllib3/gzip_multi_member")
    hx = clients.run("httpx", f"{base}httpx/gzip_multi_member")
    cu = clients.run("curl", f"{base}curl/gzip_multi_member")
    assert u3["ok"] and u3["body_len"] == 145 and u3["matches_payload"]
    assert hx["ok"] and hx["body_len"] == 20 and hx["is_payload_prefix"]
    assert cu["ok"] is False and cu["returncode"] == 23


def test_double_list_is_never_decoded_by_aiohttp(wire):
    _server, base = wire
    aio = clients.run("aiohttp", f"{base}aiohttp/gzip_double_list")
    assert aio["ok"] and aio["body_len"] == 165 and aio["matches_payload"] is False
    req = clients.run("requests", f"{base}requests/gzip_double_list")
    assert req["ok"] and req["body_len"] == 145 and req["matches_payload"]


def test_br_plain_passes_through_httpx_and_fails_curl(wire):
    _server, base = wire
    hx = clients.run("httpx", f"{base}httpx/br_plain")
    assert hx["ok"] and hx["body_len"] == 145 and hx["matches_payload"]
    cu = clients.run("curl", f"{base}curl/br_plain")
    assert cu["ok"] is False and cu["returncode"] == 61
    assert "Unrecognized or bad HTTP Content" in cu["error_message"]


def test_control_cell_decodes_for_five_and_stays_raw_for_urllib(wire):
    _server, base = wire
    for client in ("requests", "urllib3", "httpx", "aiohttp", "curl"):
        outcome = clients.run(client, f"{base}{client}/gzip_ok")
        assert outcome["ok"] and outcome["body_len"] == 145 and outcome["matches_payload"], client
    urllib_outcome = clients.run("urllib", f"{base}urllib/gzip_ok")
    assert urllib_outcome["ok"] and urllib_outcome["body_len"] == 142
    assert urllib_outcome["starts_gzip"] and not urllib_outcome["matches_payload"]


def test_chunked_cut_stream_returns_the_prefix_without_error(wire):
    _server, base = wire
    response = requests.get(f"{base}requests/chunked_gzip_trunc_half", timeout=15)
    assert response.status_code == 200
    assert len(response.content) == 40
    assert cells.PAYLOAD.startswith(response.content)


def test_head_and_304_responses_have_no_body_to_decode(wire):
    _server, base = wire
    head = requests.head(f"{base}requests/head_gzip_ok", timeout=15)
    assert head.status_code == 200 and head.content == b""
    head_httpx = clients.run("httpx", f"{base}httpx/head_gzip_ok", method="HEAD")
    assert head_httpx["ok"] and head_httpx["status"] == 200 and head_httpx["body_len"] == 0
    got = requests.get(f"{base}requests/not_modified_gzip", timeout=15)
    assert got.status_code == 304 and got.content == b""
    with pytest.raises(urllib.error.HTTPError) as caught:
        urllib.request.urlopen(f"{base}urllib/not_modified_gzip", timeout=15)
    assert caught.value.code == 304
