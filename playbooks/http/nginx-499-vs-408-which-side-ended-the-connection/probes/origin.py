"""A loopback origin whose first byte a probe delays, and which counts what it finished.

The upstream side of every scenario is this server: a real socket, a real response, and a
counter for the responses it completed after the client in front of nginx had already gone.
"""
from __future__ import annotations

import http.server
import threading
import time


class _Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:                     # noqa: N802 - the name http.server calls
        self._answer()

    def do_POST(self) -> None:                    # noqa: N802 - the name http.server calls
        self._answer()

    def _answer(self) -> None:
        origin: "Origin" = self.server.origin       # type: ignore[attr-defined]
        origin.requests += 1
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if origin.delay:
            time.sleep(origin.delay)
        body = b"y" * origin.body_bytes
        try:
            self.send_response(origin.status)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)
            self.wfile.flush()
            self.close_connection = True
            origin.completed += 1
        except (BrokenPipeError, ConnectionResetError):
            origin.aborted += 1

    def log_message(self, format: str, *args) -> None:      # noqa: A002 - stdlib signature
        return


class Origin:
    def __init__(self, delay: float = 0.0, body_bytes: int = 2000, status: int = 200) -> None:
        self.delay = delay
        self.body_bytes = body_bytes
        self.status = status
        self.requests = 0
        self.completed = 0
        self.aborted = 0
        self._server: http.server.ThreadingHTTPServer | None = None

    def start(self) -> "Origin":
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        server.daemon_threads = True
        server.origin = self                     # type: ignore[attr-defined]
        self._server = server
        threading.Thread(target=server.serve_forever, daemon=True).start()
        return self

    @property
    def address(self) -> tuple[str, int]:
        assert self._server is not None
        host, port = self._server.server_address[:2]
        return str(host), int(port)

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    def counts(self) -> dict:
        return {"requests": self.requests, "completed": self.completed,
                "aborted": self.aborted}

    def __enter__(self) -> "Origin":
        return self.start()

    def __exit__(self, *exc_info) -> None:
        self.stop()
