"""A loopback origin that ends a response the way a broken server does.

Each 200 response is well-formed up to the point where the body stops: the head promises a
length or a chunked body the server never finishes, and the socket is then closed with a FIN,
closed with a reset, or held open without another byte. The framing is the only thing that
changes, so a client's exception can be attributed to one ending at a time.
"""
from __future__ import annotations

import gzip
import json
import socket
import socketserver
import struct
import threading
import time
from dataclasses import dataclass, field

BLOCK = b"abcdefghij" * 100          # 1,000 bytes of body, sent in slices
SHORT = 400                          # the body a truncated response delivers


@dataclass(frozen=True)
class Ending:
    """One way for a response to stop, spelled out in the bytes on the wire."""

    name: str
    note: str
    framing: str                     # "length", "chunked", "close", or "bad"
    declared: int                    # body bytes the head promises
    delivered: int                   # body bytes the server writes
    closing: str                     # "fin" or "rst"
    hold_open_s: float = 0.0         # seconds the socket stays open after the last byte
    encoding: str = ""               # Content-Encoding, if the body is compressed


# The truncated body is a compressed stream whose length is honest: the transfer completes and
# the decoder fails, which is a different layer from a body that never arrives. The payload is
# incompressible so that cutting it at 100 bytes really cuts the stream.
_GZIP = gzip.compress(bytes(range(256)) * 2, mtime=0)
_GZIP_SHORT = _GZIP[:100]

ENDINGS: dict[str, Ending] = {
    "cl_short_fin": Ending("cl_short_fin", "Content-Length 1000, 400 bytes, then FIN",
                           "length", 1000, SHORT, "fin"),
    "cl_short_rst": Ending("cl_short_rst", "Content-Length 1000, 400 bytes, then RST",
                           "length", 1000, SHORT, "rst"),
    "cl_stall": Ending("cl_stall", "Content-Length 1000, 400 bytes, socket held open",
                       "length", 1000, SHORT, "fin", hold_open_s=3.0),
    "cl_exact": Ending("cl_exact", "Content-Length 400, 400 bytes (control)",
                       "length", SHORT, SHORT, "fin"),
    "chunk_no_last_fin": Ending("chunk_no_last_fin",
                                "two complete chunks, no zero chunk, then FIN",
                                "chunked", 0, 300, "fin"),
    "chunk_no_last_rst": Ending("chunk_no_last_rst",
                                "two complete chunks, no zero chunk, then RST",
                                "chunked", 0, 300, "rst"),
    "chunk_mid_fin": Ending("chunk_mid_fin", "chunk of 500 announced, 200 sent, then FIN",
                            "chunked", 0, 200, "fin"),
    "chunk_mid_rst": Ending("chunk_mid_rst", "chunk of 500 announced, 200 sent, then RST",
                            "chunked", 0, 200, "rst"),
    "chunk_bad_size": Ending("chunk_bad_size", "chunk size line 'zz', then FIN",
                             "bad", 0, 0, "fin"),
    "chunk_ok": Ending("chunk_ok", "complete chunked body with the zero chunk (control)",
                       "chunked", 0, 300, "fin"),
    "gz_short": Ending("gz_short", "Content-Length 100, a gzip stream cut at 100 bytes",
                       "length", len(_GZIP_SHORT), len(_GZIP_SHORT), "fin", encoding="gzip"),
    "cl_full_rst": Ending("cl_full_rst", "Content-Length 400, 400 bytes, then RST",
                          "length", SHORT, SHORT, "rst"),
    "chunk_ok_rst": Ending("chunk_ok_rst", "complete chunked body, then RST",
                           "chunked", 0, 300, "rst"),
    "close_ok": Ending("close_ok", "HTTP/1.0, no length, 400 bytes, close (control)",
                       "close", 0, SHORT, "fin"),
}


def body_bytes(ending: Ending) -> bytes:
    if ending.name == "gz_short":
        return _GZIP_SHORT
    return BLOCK[:ending.delivered]


def chunked_bytes(ending: Ending) -> bytes:
    """The chunked body, cut wherever the ending says."""
    if ending.name in {"chunk_ok", "chunk_ok_rst"}:
        return (b"64\r\n" + BLOCK[:100] + b"\r\n"
                b"c8\r\n" + BLOCK[:200] + b"\r\n0\r\n\r\n")
    if ending.name == "chunk_bad_size":
        return b"zz\r\n"
    if ending.name == "chunk_mid_fin" or ending.name == "chunk_mid_rst":
        return b"1f4\r\n" + BLOCK[:200]
    # Two complete chunks and no terminal one: every byte that was promised arrived.
    return b"64\r\n" + BLOCK[:100] + b"\r\n" + b"c8\r\n" + BLOCK[:200] + b"\r\n"


def head(ending: Ending) -> bytes:
    if ending.framing == "close":
        return (b"HTTP/1.0 200 OK\r\nContent-Type: text/plain; charset=utf-8\r\n"
                b"Connection: close\r\n\r\n")
    lines = [b"HTTP/1.1 200 OK", b"Content-Type: text/plain; charset=utf-8",
             b"Connection: close"]
    if ending.framing == "chunked" or ending.framing == "bad":
        lines.append(b"Transfer-Encoding: chunked")
    else:
        lines.append(f"Content-Length: {ending.declared}".encode())
    if ending.encoding:
        lines.append(f"Content-Encoding: {ending.encoding}".encode())
    return b"\r\n".join(lines) + b"\r\n\r\n"


def payload(ending: Ending) -> bytes:
    if ending.framing == "chunked" or ending.framing == "bad":
        return head(ending) + chunked_bytes(ending)
    return head(ending) + body_bytes(ending)


@dataclass
class Arrival:
    """One request the origin actually received."""

    connection: int
    method: str
    target: str
    content_length: int
    at: float = field(default_factory=time.monotonic)


class Origin:
    """The server, its connection log, and a way to run it inside a test."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0) -> None:
        self.arrivals: list[Arrival] = []
        self.sent: list[dict] = []
        self._lock = threading.Lock()
        self._connections = 0
        origin = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                origin._serve(self.request, self.client_address)

        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address = True
            daemon_threads = True

        self._server = Server((host, port), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.02},
                                        daemon=True)

    @property
    def port(self) -> int:
        return self._server.server_address[1]

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def __enter__(self) -> "Origin":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def arrivals_for(self, target: str) -> list[Arrival]:
        with self._lock:
            return [row for row in self.arrivals if row.target == target]

    def _read_head(self, sock: socket.socket) -> bytes:
        data = b""
        sock.settimeout(10.0)
        while b"\r\n\r\n" not in data:
            piece = sock.recv(65536)
            if not piece:
                return data
            data += piece
        return data

    def _serve(self, sock: socket.socket, address) -> None:
        with self._lock:
            self._connections += 1
            connection = self._connections
        try:
            raw = self._read_head(sock)
            if not raw:
                return
            head_text = raw.split(b"\r\n\r\n", 1)[0].decode("latin-1")
            request_line = head_text.split("\r\n")[0]
            parts = request_line.split()
            method = parts[0] if parts else ""
            target = parts[1] if len(parts) > 1 else ""
            length = 0
            for line in head_text.split("\r\n")[1:]:
                name, _, value = line.partition(":")
                if name.strip().lower() == "content-length":
                    length = int(value.strip() or 0)
            with self._lock:
                self.arrivals.append(Arrival(connection, method, target, length))
            # Drain a request body so the origin can answer a POST as it would in production.
            body = raw.split(b"\r\n\r\n", 1)[1]
            while len(body) < length:
                piece = sock.recv(65536)
                if not piece:
                    break
                body += piece
            name = target.rstrip("/").split("/")[-1].split("?")[0]
            ending = ENDINGS.get(name)
            if ending is None:
                sock.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n"
                             b"Connection: close\r\n\r\n")
                return
            data = payload(ending)
            sock.sendall(data)
            with self._lock:
                self.sent.append({"connection": connection, "ending": ending.name,
                                  "bytes": len(data)})
            if ending.hold_open_s:
                time.sleep(ending.hold_open_s)
            if ending.closing == "rst":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                sock.close()
            else:
                sock.shutdown(socket.SHUT_WR)
                sock.close()
        except (BrokenPipeError, ConnectionResetError, OSError):
            return


def main() -> None:
    with Origin(port=int(__import__("sys").argv[1]) if len(__import__("sys").argv) > 1 else 0) as origin:
        print(json.dumps({"base": origin.base, "endings": list(ENDINGS)}))
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
