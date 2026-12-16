"""A WebSocket origin written on a bare TCP socket, so every ending is under our control.

The origin answers the HTTP/1.1 upgrade itself, writes frames with the helpers below, and ends
the connection in the way the request path names. It records what it sent and every frame the
client sent back, which is how the record knows which close code each client put on the wire
rather than which one it reported to its caller.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import socket
import struct
import time

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

#: Every ending the origin can produce, grouped by what decides the outcome.
SCENARIOS = {
    # A close frame arrives, valid, and the connection then ends.
    "normal": "close 1000 with a reason",
    "gone": "close 1001",
    "internal": "close 1011",
    "restart": "close 1012",
    "too_big": "close 1009",
    # No close frame arrives.
    "fin_no_close": "text, then FIN",
    "rst_no_close": "text, then RST",
    "truncated": "frame announces 100 bytes, 40 sent, then FIN",
    # A close frame arrives and then the transport is reset.
    "close_then_rst": "close 1000, then RST",
    # A close frame arrives that the client must reject.
    "bad_reason_utf8": "close 1000 whose reason is not UTF-8",
    "close_1005": "close frame carrying 1005",
    "close_one_byte": "close frame with a one-byte payload",
    "masked": "text frame masked by the server",
    "text_bad_utf8": "text frame whose payload is not UTF-8, then close 1000",
    # No WebSocket connection is established.
    "reject403": "HTTP 403 to the upgrade",
    "reject400": "HTTP 400 to the upgrade",
    "stall": "upgrade accepted on the socket, no answer",
    "ping_timeout": "handshake done, pings ignored",
}

#: Endings the library-origin probe adds, where the library's own policy decides the code.
LIB_SCENARIOS = {
    "lib_oversize": "message above the server's max_size",
    "lib_ping_timeout": "the server's keepalive gets no pong",
}

FRAME_TEXT = 0x1
FRAME_BINARY = 0x2
FRAME_CLOSE = 0x8
FRAME_PING = 0x9
FRAME_PONG = 0xA


def accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


def frame(opcode: int, payload: bytes = b"", fin: bool = True) -> bytes:
    first = (0x80 if fin else 0) | opcode
    size = len(payload)
    if size < 126:
        head = struct.pack("!BB", first, size)
    elif size < 1 << 16:
        head = struct.pack("!BBH", first, 126, size)
    else:
        head = struct.pack("!BBQ", first, 127, size)
    return head + payload


def close_frame(code: int, reason: bytes = b"") -> bytes:
    return frame(FRAME_CLOSE, struct.pack("!H", code) + reason)


async def read_frame(reader):
    """One client frame, unmasked, or None at end of stream."""
    head = await reader.readexactly(2)
    first, second = head[0], head[1]
    length = second & 0x7F
    if length == 126:
        length = struct.unpack("!H", await reader.readexactly(2))[0]
    elif length == 127:
        length = struct.unpack("!Q", await reader.readexactly(8))[0]
    mask = await reader.readexactly(4) if second & 0x80 else b""
    payload = await reader.readexactly(length)
    if mask:
        payload = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
    return {"opcode": first & 0x0F, "fin": bool(first & 0x80), "masked": bool(second & 0x80),
            "payload": payload.hex() if (first & 0x0F) in (FRAME_PING, FRAME_PONG) else "",
            "length": length, "code": struct.unpack("!H", payload[:2])[0] if
            (first & 0x0F) == FRAME_CLOSE and len(payload) >= 2 else None,
            "reason": payload[2:].decode("utf-8", "replace") if (first & 0x0F) == FRAME_CLOSE
            else None}


async def read_head(reader) -> bytes:
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = await reader.read(1024)
        if not chunk:
            break
        data += chunk
    return data


def header(head: bytes, name: str) -> str:
    for line in head.decode("latin-1").split("\r\n")[1:]:
        if line.lower().startswith(name.lower() + ":"):
            return line.split(":", 1)[1].strip()
    return ""


def reset(writer) -> None:
    sock = writer.get_extra_info("socket")
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    writer.transport.abort()


class Origin:
    """A server that plays one ending per request path, and writes a record for each."""

    def __init__(self, port: int = 0, log_path: str | None = None):
        self.port = port
        self.log_path = log_path
        self.records: list[dict] = []
        self._server: asyncio.AbstractServer | None = None

    @property
    def uri_base(self) -> str:
        return f"ws://127.0.0.1:{self.port}"

    async def start(self) -> "Origin":
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", self.port)
        self.port = self._server.sockets[0].getsockname()[1]
        return self

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
        if self.log_path:
            with open(self.log_path, "w", encoding="utf-8") as handle:
                for record in self.records:
                    handle.write(json.dumps(record, sort_keys=True) + "\n")

    async def _handle(self, reader, writer):
        started = time.monotonic()
        head = await read_head(reader)
        target = head.decode("latin-1").split("\r\n")[0].split(" ")[1].lstrip("/")
        path, _, query = target.partition("?")
        record = {"path": path, "query": query, "sent": [], "received": [], "ending": path,
                  "client_key": header(head, "Sec-WebSocket-Key")}

        if path in {"reject403", "reject400"}:
            code = path[-3:]
            writer.write(f"HTTP/1.1 {code} No\r\nContent-Length: 0\r\n"
                         "Connection: close\r\n\r\n".encode())
            await writer.drain()
            record["status"] = int(code)
            record["sent"].append({"frame": "http", "code": int(code)})
            record["seconds"] = round(time.monotonic() - started, 3)
            self.records.append(record)
            writer.close()
            return

        if path == "stall":
            await self._listen(reader, record, 3.0, writer)
            record["seconds"] = round(time.monotonic() - started, 3)
            self.records.append(record)
            writer.close()
            return

        writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
                      "Connection: Upgrade\r\n"
                      f"Sec-WebSocket-Accept: {accept_key(record['client_key'])}\r\n\r\n").encode())
        await writer.drain()
        try:
            await self._play(path, reader, writer, record)
        except (ConnectionError, asyncio.IncompleteReadError):
            record["origin_error"] = "client closed early"
        finally:
            record["seconds"] = round(time.monotonic() - started, 3)
            self.records.append(record)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:                                   # noqa: BLE001 - transport gone
                pass

    async def _listen(self, reader, record, timeout, writer=None, pong=False):
        """Read the client's frames until it closes, until ``timeout``, or until it resets.

        With ``pong`` set, a ping is answered the way a conforming server answers it, which is
        what keeps an idle intermediary from mistaking a monitored connection for a dead one.
        """
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                item = await asyncio.wait_for(read_frame(reader),
                                              max(0.01, deadline - time.monotonic()))
            except asyncio.TimeoutError:
                return
            except (asyncio.IncompleteReadError, ConnectionError):
                record["received_eof"] = True
                return
            except Exception as exc:                            # noqa: BLE001 - recorded
                record["received_error"] = type(exc).__name__
                return
            record["received"].append(item)
            if pong and item["opcode"] == FRAME_PING and writer is not None:
                writer.write(frame(FRAME_PONG, bytes.fromhex(item.get("payload", ""))))
                await writer.drain()

    async def _play(self, path, reader, writer, record):        # noqa: C901 - one branch each
        if path == "normal":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1000, b"done"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1000}]
        elif path == "gone":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1001, b"restart"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1001}]
        elif path == "internal":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1011, b"oops"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1011}]
        elif path == "restart":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1012, b"restart"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1012}]
        elif path == "too_big":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1009, b"too big"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1009}]
        elif path == "fin_no_close":
            writer.write(frame(FRAME_TEXT, b"hello"))
            await writer.drain()
            writer.write_eof()                    # a FIN with no close frame, which is the ending
            record["sent"].append({"frame": "text", "bytes": 5})
            record["fin"] = True
        elif path == "rst_no_close":
            writer.write(frame(FRAME_TEXT, b"hello"))
            record["sent"].append({"frame": "text", "bytes": 5})
            await writer.drain()
            reset(writer)
            record["reset"] = True
            await self._listen(reader, record, 0.4, writer, pong=True)
            return
        elif path == "truncated":
            writer.write(frame(FRAME_TEXT, b"hello") + struct.pack("!BB", 0x81, 100) + b"x" * 40)
            await writer.drain()
            writer.write_eof()
            record["fin"] = True
            record["sent"] += [{"frame": "text", "bytes": 5},
                               {"frame": "text", "declared": 100, "bytes": 40}]
        elif path == "close_then_rst":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1000, b"done"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1000}]
            await writer.drain()
            await asyncio.sleep(0.02)             # the close frame is on the wire before the RST
            reset(writer)
            record["reset"] = True
            return
        elif path == "bad_reason_utf8":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1000, b"\xff\xfe"))
            record["sent"] += [{"frame": "text", "bytes": 5},
                               {"frame": "close", "code": 1000, "reason": "invalid utf-8"}]
        elif path == "close_1005":
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1005))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": 1005}]
        elif path == "reserved_1006":
            # The one code RFC 6455 reserves for absence: an endpoint must never send it. No
            # conforming origin produces this ending, so it sits outside SCENARIOS and is
            # measured by its own probe rather than as a matrix row.
            writer.write(frame(FRAME_TEXT, b"hello") + close_frame(1006, b"reserved"))
            record["sent"] += [{"frame": "text", "bytes": 5},
                               {"frame": "close", "code": 1006, "reason": "reserved"}]
        elif path == "close_one_byte":
            writer.write(frame(FRAME_TEXT, b"hello") + frame(FRAME_CLOSE, b"\x03"))
            record["sent"] += [{"frame": "text", "bytes": 5}, {"frame": "close", "code": None}]
        elif path == "masked":
            mask = b"\x01\x02\x03\x04"
            payload = b"hello"
            body = bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))
            writer.write(struct.pack("!BB", 0x81, 0x80 | len(payload)) + mask + body
                         + close_frame(1000))
            record["sent"] += [{"frame": "text", "masked": True}, {"frame": "close", "code": 1000}]
        elif path == "text_bad_utf8":
            writer.write(frame(FRAME_TEXT, b"he\xffllo") + close_frame(1000))
            record["sent"] += [{"frame": "text", "invalid": True}, {"frame": "close", "code": 1000}]
        elif path == "silent":
            # Silent for three seconds, answering pings so an intermediary sees traffic, then a
            # close frame of its own: the ending a keepalive is supposed to buy.
            await self._listen(reader, record, 3.0, writer, pong=True)
            writer.write(close_frame(1000, b"bye"))
            await writer.drain()
            record["sent"].append({"frame": "close", "code": 1000})
            await self._listen(reader, record, 1.0, writer, pong=True)
            return
        elif path == "ping_timeout":
            await self._listen(reader, record, 2.5)
            record["sent"].append({"frame": "none"})
            return
        elif path == "oversize_reply":
            # Read until the client's message is complete, then answer 1009 ourselves.
            await asyncio.sleep(0.4)
            writer.write(close_frame(1009, b"too big"))
            record["sent"].append({"frame": "close", "code": 1009})
        await writer.drain()
        await self._listen(reader, record, 1.5, writer, pong=True)


async def main() -> None:
    origin = await Origin(0, "scratch/origin_log.jsonl").start()
    print(origin.uri_base)
    await asyncio.sleep(30)


if __name__ == "__main__":
    asyncio.run(main())
