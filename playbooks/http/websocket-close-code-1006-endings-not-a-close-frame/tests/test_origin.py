"""The origin, the wire reader and the intermediary, tested against themselves."""
from __future__ import annotations

import asyncio
import pathlib
import struct
import sys
import time

import pytest

HERE = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "sandbox"))

import intermediary  # noqa: E402 - after sandbox/ is on the path
import wireclient  # noqa: E402
import wsorigin  # noqa: E402


def test_accept_key_matches_the_rfc_example():
    # RFC 6455 section 1.3: this key produces this accept value.
    assert wsorigin.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


def test_frame_lengths_cross_the_125_and_65535_boundaries():
    for size, header in ((5, 2), (126, 4), (70000, 10)):
        built = wsorigin.frame(0x2, b"x" * size)
        assert len(built) == size + header
        assert built[1] & 0x7F in (size if size < 126 else 126 if size < 65536 else 127,
                                   126, 127)


def test_close_frame_carries_the_code_in_network_order():
    built = wsorigin.close_frame(1009, b"too big")
    assert built[0] == 0x88
    assert struct.unpack("!H", built[2:4])[0] == 1009


async def read_one(data: bytes) -> dict:
    reader = asyncio.StreamReader()
    reader.feed_data(data)
    reader.feed_eof()
    return await wireclient.read_frame(reader)


def test_wire_reader_parses_a_close_frame():
    frame = asyncio.run(read_one(wsorigin.close_frame(1011, b"oops")))
    assert frame["opcode"] == "close"
    assert frame["code"] == 1011
    assert frame["reason"] == "oops"


def test_wire_reader_reports_a_short_frame():
    with pytest.raises(wireclient.Incomplete) as caught:
        asyncio.run(read_one(struct.pack("!BB", 0x81, 100) + b"x" * 40))
    assert caught.value.declared == 100
    assert caught.value.got == 40


def test_origin_plays_the_normal_ending():
    async def run():
        origin = await wsorigin.Origin(0).start()
        try:
            return await wireclient.observe("127.0.0.1", origin.port, "normal")
        finally:
            await origin.stop()

    record = asyncio.run(run())
    assert record["status"] == 101
    assert [frame["opcode"] for frame in record["frames"]] == ["text", "close"]
    assert record["frames"][-1]["code"] == 1000
    assert record["ended"] == "fin"


def test_origin_records_the_frame_the_client_sent():
    async def run():
        import clients
        origin = await wsorigin.Origin(0).start()
        try:
            await clients.probe("ws_async", f"{origin.uri_base}/gone?c=test", "gone")
            await asyncio.sleep(0.1)
            return origin.records
        finally:
            await origin.stop()

    records = asyncio.run(run())
    sent = [frame for frame in records[0]["received"]]
    assert sent and sent[-1]["opcode"] == wsorigin.FRAME_CLOSE
    assert sent[-1]["code"] == 1001


def test_the_intermediary_cuts_a_quiet_connection():
    async def run():
        origin = await wsorigin.Origin(0).start()
        proxy = await intermediary.Intermediary(("127.0.0.1", origin.port), idle=0.3).start()
        try:
            started = time.monotonic()
            record = await wireclient.observe("127.0.0.1", proxy.port, "silent", timeout=2.0)
            return record, proxy, time.monotonic() - started
        finally:
            await proxy.stop()
            await origin.stop()

    record, proxy, seconds = asyncio.run(run())
    assert record["ended"] == "fin"
    assert proxy.cuts == 1
    assert seconds < 1.5
