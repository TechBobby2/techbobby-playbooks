"""A WebSocket client that reads frames itself, so the record shows the wire.

It performs the upgrade with a key it chooses, then reads frames until the connection ends,
recording the declared length, the bytes actually delivered, the close code, and whether the
stream ended with a FIN or a reset. Nothing is masked on the way out except the closing frame
the RFC requires.
"""
from __future__ import annotations

import asyncio
import base64
import os
import struct
from time import monotonic

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OPCODES = {0x0: "continuation", 0x1: "text", 0x2: "binary", 0x8: "close", 0x9: "ping",
           0xA: "pong"}


def masked(opcode: int, payload: bytes = b"") -> bytes:
    key = os.urandom(4)
    body = bytes(byte ^ key[i % 4] for i, byte in enumerate(payload))
    size = len(payload)
    head = (struct.pack("!BB", 0x80 | opcode, 0x80 | size) if size < 126
            else struct.pack("!BBH", 0x80 | opcode, 0x80 | 126, size))
    return head + key + body


async def read_frame(reader) -> dict:
    head = await reader.readexactly(2)
    first, second = head[0], head[1]
    size = second & 0x7F
    if size == 126:
        size = struct.unpack("!H", await reader.readexactly(2))[0]
    elif size == 127:
        size = struct.unpack("!Q", await reader.readexactly(8))[0]
    mask = await reader.readexactly(4) if second & 0x80 else b""
    body = b""
    try:
        body = await reader.readexactly(size)
    except asyncio.IncompleteReadError as exc:
        body = exc.partial
        raise Incomplete(first & 0x0F, size, len(body)) from None
    if mask:
        body = bytes(byte ^ mask[i % 4] for i, byte in enumerate(body))
    item = {"opcode": OPCODES.get(first & 0x0F, hex(first & 0x0F)), "declared": size,
            "bytes": len(body), "fin": bool(first & 0x80), "masked": bool(second & 0x80)}
    if (first & 0x0F) == 0x8:
        item["code"] = struct.unpack("!H", body[:2])[0] if len(body) >= 2 else None
        item["reason"] = body[2:].decode("utf-8", "replace") if len(body) >= 2 else ""
        item["reason_bytes"] = len(body) - 2 if len(body) >= 2 else 0
    return item


class Incomplete(Exception):
    def __init__(self, opcode: int, declared: int, got: int):
        super().__init__(f"frame declared {declared}, {got} bytes arrived")
        self.opcode, self.declared, self.got = opcode, declared, got


async def observe(host: str, port: int, path: str, timeout: float = 3.0) -> dict:
    """One connection, read to its end, as a record of frames and of how the stream ended."""
    started = monotonic()
    result = {"path": path, "status": None, "frames": [], "ended": None, "seconds": 0.0,
              "error": ""}
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), timeout)
    except Exception as exc:                                   # noqa: BLE001 - it is the result
        result.update(ended="connect_failed", error=type(exc).__name__)
        return result
    key = base64.b64encode(os.urandom(16)).decode()
    request = (f"GET /{path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\n"
               f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n")
    writer.write(request.encode())
    await writer.drain()
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout)
    except asyncio.TimeoutError:
        result.update(ended="no_answer", seconds=monotonic() - started)
        writer.close()
        return result
    except (ConnectionError, asyncio.IncompleteReadError) as exc:
        result.update(ended="closed_in_handshake", error=type(exc).__name__,
                      seconds=monotonic() - started)
        writer.close()
        return result
    lines = head.decode("latin-1").split("\r\n")
    result["status"] = int(lines[0].split(" ")[1]) if lines and " " in lines[0] else None
    if result["status"] != 101:
        result.update(ended="http_error", seconds=monotonic() - started)
        writer.close()
        return result
    try:
        while True:
            item = await asyncio.wait_for(read_frame(reader), timeout)
            result["frames"].append(item)
            if item["opcode"] == "close":
                writer.write(masked(0x8, struct.pack("!H", 1000)))
                await writer.drain()
            if item["opcode"] == "ping":
                writer.write(masked(0xA, b""))
                await writer.drain()
    except asyncio.TimeoutError:
        result["ended"] = "timeout"
    except Incomplete as exc:
        result.update(ended="short_frame", error=str(exc))
    except asyncio.IncompleteReadError:
        result["ended"] = "fin"
    except ConnectionResetError:
        result["ended"] = "reset"
    except ConnectionError as exc:
        result["ended"] = f"closed:{type(exc).__name__}"
    result["seconds"] = round(monotonic() - started, 3)
    writer.close()
    try:
        await writer.wait_closed()
    except Exception:                                          # noqa: BLE001 - already gone
        pass
    return result
