"""A raw HTTP/1.1 server that answers with exactly the bytes a cell names.

It runs on 127.0.0.1 on an ephemeral port. The request path is /c/<client>/<cell>; the
client segment is only a label the server records next to the request headers, so the
article can state what Accept-Encoding each client sent on the wire.

Each cell names its framing: "length" (Content-Length, Connection: close), "chunked"
(Transfer-Encoding: chunked), "close" (no length, body ends at connection close) or
"keepalive" (Content-Length, Connection: keep-alive; the connection waits for a second
request until the client closes it). A HEAD cell answers with headers only and a
Content-Length equal to the GET body; a 304 cell sends no body and no length.
"""
from __future__ import annotations

import socket
import threading
import time

REASONS = {200: "OK", 204: "No Content", 304: "Not Modified", 404: "Not Found"}
KEEPALIVE_IDLE_S = 2.0


class WireServer:
    def __init__(self, cells: dict[str, dict]) -> None:
        self.cells = cells
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self.port: int | None = None

    def start(self) -> int:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        sock.listen(128)
        self._sock = sock
        self.port = sock.getsockname()[1]
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self.port

    def stop(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2)

    def _accept_loop(self) -> None:
        assert self._sock is not None
        while True:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(5)
            while True:
                data = b""
                while b"\r\n\r\n" not in data and len(data) < 65536:
                    try:
                        chunk = conn.recv(4096)
                    except socket.timeout:
                        return
                    if not chunk:
                        return
                    data += chunk
                if not data:
                    return
                head = data.split(b"\r\n\r\n", 1)[0].decode("latin1")
                lines = head.split("\r\n")
                parts = lines[0].split()
                method = parts[0]
                path = parts[1] if len(parts) > 1 else "/"
                headers = {}
                for line in lines[1:]:
                    if ":" in line:
                        key, value = line.split(":", 1)
                        headers[key.strip().lower()] = value.strip()
                segments = path.split("?")[0].strip("/").split("/")
                client = segments[1] if len(segments) > 1 else "?"
                name = segments[2] if len(segments) > 2 else "?"
                cell = self.cells.get(name)
                if cell is None:
                    self._send(conn, b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n"
                                     b"Connection: close\r\n\r\n", b"")
                    return
                with self._lock:
                    self.requests.append({
                        "client": client, "cell": name, "method": method,
                        "accept_encoding": headers.get("accept-encoding"),
                        "user_agent": headers.get("user-agent"),
                        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                    })
                keep_open = self._respond(conn, cell, method)
                if not keep_open:
                    return
                conn.settimeout(KEEPALIVE_IDLE_S)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _respond(self, conn: socket.socket, cell: dict, method: str) -> bool:
        status = cell["status"]
        framing = cell.get("framing", "length")
        body = cell["body"]
        is_head = method == "HEAD"
        bodyless = is_head or status in (204, 304)
        send_body = b"" if bodyless else body
        status_line = f"HTTP/1.1 {status} {REASONS.get(status, 'Status')}\r\n"
        header_lines = ""
        if cell["header"] is not None:
            header_lines += f"Content-Encoding: {cell['header']}\r\n"
        chunked = framing == "chunked" and not bodyless
        if status not in (204, 304):
            header_lines += "Content-Type: application/json\r\n"
            if chunked:
                header_lines += "Transfer-Encoding: chunked\r\n"
            elif framing != "close":
                header_lines += f"Content-Length: {len(body)}\r\n"
        header_lines += ("Connection: keep-alive\r\n" if framing == "keepalive"
                         else "Connection: close\r\n")
        if chunked:
            step = cell.get("chunk", 17)
            pieces = b""
            for index in range(0, len(send_body), step):
                piece = send_body[index:index + step]
                pieces += f"{len(piece):x}\r\n".encode() + piece + b"\r\n"
            pieces += b"0\r\n\r\n"
            self._send(conn, (status_line + header_lines + "\r\n").encode("latin1"), pieces)
        else:
            self._send(conn, (status_line + header_lines + "\r\n").encode("latin1"), send_body)
        return framing == "keepalive"

    @staticmethod
    def _send(conn: socket.socket, head: bytes, body: bytes) -> None:
        try:
            conn.sendall(head + body)
        except OSError:
            # A client that raises on the headers may close before the body is written.
            pass

    def advertised(self) -> dict[str, dict]:
        """What each client label sent as Accept-Encoding, and how often."""
        out: dict[str, dict] = {}
        with self._lock:
            requests = list(self.requests)
        for row in requests:
            client = row["client"]
            entry = out.setdefault(client, {"values": {}, "requests": 0})
            entry["requests"] += 1
            key = row["accept_encoding"] if row["accept_encoding"] is not None else "(absent)"
            entry["values"][key] = entry["values"].get(key, 0) + 1
        return out
