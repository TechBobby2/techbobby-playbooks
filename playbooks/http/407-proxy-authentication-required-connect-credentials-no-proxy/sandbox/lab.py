"""A local origin server and an authenticating HTTP proxy for the 407 measurements.

The proxy speaks just enough HTTP/1.1 to serve absolute-form GET requests and CONNECT
tunnels, requires `Proxy-Authorization: Basic ...` when `auth` is set, and logs every
request line and header it receives.
"""
from __future__ import annotations

import base64
import http.server
import pathlib
import socket
import socketserver
import ssl
import threading
from urllib.parse import urlsplit

HERE = pathlib.Path(__file__).resolve().parent
CERT = HERE.parent / "cert" / "c.pem"
KEY = HERE.parent / "cert" / "k.pem"

ORIGIN_BODY = b"origin-ok\n"
DENIED_BODY = b"proxy says no\n"


def basic_token(user: str, password: str) -> str:
    return "Basic " + base64.b64encode(f"{user}:{password}".encode("utf-8")).decode("ascii")


def decode_basic(header: str | None) -> str | None:
    if not header or not header.lower().startswith("basic "):
        return None
    try:
        raw = base64.b64decode(header.split(" ", 1)[1].strip())
    except Exception:                                                      # noqa: BLE001
        return None
    return raw.decode("utf-8", "replace")


class _Origin(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def do_GET(self):                                                      # noqa: N802
        self.server.hits.append({"path": self.path, "headers": dict(self.headers)})
        body = ORIGIN_BODY
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class _ThreadingHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Origin:
    def __init__(self, tls: bool = False):
        self.server = _ThreadingHTTPServer(("127.0.0.1", 0), _Origin)
        self.server.hits = []
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(CERT, KEY)
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def hits(self) -> list[dict]:
        return self.server.hits

    def url(self, path: str = "/x") -> str:
        scheme = "https" if isinstance(self.server.socket, ssl.SSLSocket) else "http"
        return f"{scheme}://127.0.0.1:{self.port}{path}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class _Buf:
    """Minimal buffered reader over a socket so pipelined bytes are not lost."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self.data = b""

    def read_until(self, marker: bytes) -> bytes:
        while marker not in self.data:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError
            self.data += chunk
        head, _, rest = self.data.partition(marker)
        self.data = rest
        return head

    def read_exact(self, count: int) -> bytes:
        while len(self.data) < count:
            chunk = self.sock.recv(65536)
            if not chunk:
                break
            self.data += chunk
        out, self.data = self.data[:count], self.data[count:]
        return out


class _ProxyHandler(socketserver.BaseRequestHandler):
    def handle(self):                                                     # noqa: C901
        sock = self.request
        sock.settimeout(10)
        try:
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        reader = _Buf(sock)
        while True:
            try:
                head = reader.read_until(b"\r\n\r\n")
            except (EOFError, TimeoutError, ConnectionResetError):
                return
            lines = head.decode("latin1").split("\r\n")
            if not lines or not lines[0]:
                return
            try:
                method, target, _version = lines[0].split(" ", 2)
            except ValueError:
                return
            headers = {}
            order = []
            for line in lines[1:]:
                key, _, value = line.partition(":")
                headers[key.strip().lower()] = value.strip()
                order.append(key.strip().lower())
            auth_header = headers.get("proxy-authorization")
            entry = {
                "line": lines[0],
                "method": method,
                "target": target,
                "headers": order,
                "proxy_authorization": auth_header is not None,
                "auth_token": decode_basic(auth_header),
                "connection": headers.get("connection", ""),
            }
            self.server.log.append(entry)
            want = self.server.auth_token
            ok = want is None or auth_header == want
            entry["auth_ok"] = ok
            if not ok:
                body = DENIED_BODY
                sock.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\n"
                             b'Proxy-Authenticate: Basic realm="proxyguard"\r\n'
                             b"Content-Type: text/plain\r\n"
                             b"Content-Length: " + str(len(body)).encode() + b"\r\n"
                             b"Connection: close\r\n\r\n" + body)
                return
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                upstream = socket.create_connection((host, int(port)), timeout=5)
                sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if reader.data:
                    upstream.sendall(reader.data)
                    reader.data = b""
                self._pipe(sock, upstream)
                return
            parts = urlsplit(target)
            host, port = parts.hostname, parts.port or 80
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            upstream = socket.create_connection((host, port), timeout=5)
            upstream.settimeout(10)
            out = [f"{method} {path} HTTP/1.1"]
            for key in order:
                if key in ("proxy-authorization", "proxy-connection", "connection"):
                    continue
                out.append(f"{key}: {headers[key]}")
            out.append("Connection: close")
            upstream.sendall(("\r\n".join(out) + "\r\n\r\n").encode("latin1"))
            up_reader = _Buf(upstream)
            try:
                up_head = up_reader.read_until(b"\r\n\r\n").decode("latin1")
            except EOFError:
                upstream.close()
                return
            up_lines = up_head.split("\r\n")
            length = 0
            for line in up_lines[1:]:
                key, _, value = line.partition(":")
                if key.strip().lower() == "content-length":
                    length = int(value.strip())
            body = up_reader.read_exact(length) if length else b""
            upstream.close()
            keep = headers.get("connection", "").lower() != "close"
            reply = [up_lines[0]]
            for line in up_lines[1:]:
                key = line.partition(":")[0].strip().lower()
                if key in ("connection", "keep-alive", "transfer-encoding"):
                    continue
                reply.append(line)
            reply.append("Connection: " + ("keep-alive" if keep else "close"))
            sock.sendall(("\r\n".join(reply) + "\r\n\r\n").encode("latin1") + body)
            if not keep:
                return

    def _pipe(self, a: socket.socket, b: socket.socket) -> None:
        def pump(src: socket.socket, dst: socket.socket) -> None:
            try:
                while True:
                    chunk = src.recv(65536)
                    if not chunk:
                        break
                    dst.sendall(chunk)
            except OSError:
                pass
            finally:
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
        thread = threading.Thread(target=pump, args=(a, b), daemon=True)
        thread.start()
        pump(b, a)
        thread.join(timeout=5)


class _ThreadingTCPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class Proxy:
    def __init__(self, auth: str | None = None):
        self.server = _ThreadingTCPServer(("127.0.0.1", 0), _ProxyHandler)
        self.server.auth_token = basic_token(*auth.split(":", 1)) if auth else None
        self.server.log = []
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def log(self) -> list[dict]:
        return self.server.log

    @property
    def connections(self) -> int:
        return len(self.log)

    def url(self, userinfo: str | None = None) -> str:
        prefix = f"{userinfo}@" if userinfo else ""
        return f"http://{prefix}127.0.0.1:{self.port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


if __name__ == "__main__":
    origin = Origin()
    proxy = Proxy("user:p@ss")
    print("origin", origin.url(), "proxy", proxy.url())
