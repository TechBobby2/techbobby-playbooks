"""Local redirect lab: one threaded HTTP server whose behaviour depends on the path."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HITS: dict[str, int] = {}
LOCK = threading.Lock()
EXTRA: list[dict] = []

TARGET_HTML = (
    b"<!doctype html><html><head><title>target</title></head><body>"
    b"<h1 id=here>target</h1>"
    b"<a id=back301 href='/p301'>p301</a>"
    b"<a id=back302 href='/p302'>p302</a>"
    b"<a id=back303 href='/p303'>p303</a>"
    b"<a id=back307 href='/p307'>p307</a>"
    b"<a id=back308 href='/p308'>p308</a>"
    b"<a id=backns href='/p301ns'>p301ns</a>"
    b"<a id=backma0 href='/p301ma0'>p301ma0</a>"
    b"</body></html>"
)
CODES = {"/p301": 301, "/p302": 302, "/p303": 303, "/p307": 307, "/p308": 308}


def reset() -> None:
    with LOCK:
        HITS.clear()
        EXTRA.clear()


def snapshot() -> dict:
    with LOCK:
        return dict(HITS)


def make_handler(tag: str = "A"):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # noqa: D401 - quiet server
            return

        def _send(self, code: int, headers: dict | None = None, body: bytes = b"") -> None:
            self.send_response(code)
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)

        def do_GET(self) -> None:
            self._handle()

        def do_POST(self) -> None:
            self._handle()

        def _handle(self) -> None:
            path = self.path
            length = int(self.headers.get("Content-Length") or 0)
            request_body = self.rfile.read(length) if length else b""
            with LOCK:
                HITS[path] = HITS.get(path, 0) + 1
                EXTRA.append({"tag": tag, "method": self.command, "path": path})
            if path.startswith("/echo"):
                payload = {
                    "tag": tag, "method": self.command,
                    "body": request_body.decode("utf-8", "replace"),
                    "authorization": self.headers.get("Authorization"),
                    "cookie": self.headers.get("Cookie"),
                    "content_type": self.headers.get("Content-Type"),
                }
                out = json.dumps(payload).encode()
                self._send(200, {"Content-Type": "application/json"}, out)
                return
            if path.startswith("/hop/"):
                n = int(path.rsplit("/", 1)[-1])
                if n <= 0:
                    self._send(200, {"Content-Type": "text/plain"}, b"OK hop=0\n")
                else:
                    self._send(302, {"Location": f"/hop/{n - 1}"})
                return
            if path == "/loop/a":
                self._send(302, {"Location": "/loop/b"})
                return
            if path == "/loop/b":
                self._send(302, {"Location": "/loop/a"})
                return
            if path.startswith("/r/"):
                # /r/<code>/<host>:<port>[/<path>]
                _, _, code_s, target = path.split("/", 3)
                code = int(code_s)
                location = f"http://{target}"
                self._send(code, {"Location": location})
                return
            if path == "/target":
                self._send(200, {"Content-Type": "text/html", "Cache-Control": "no-store"},
                           TARGET_HTML)
                return
            if path in CODES:
                self._send(CODES[path], {"Location": "/target"})
                return
            if path == "/p301ns":
                self._send(301, {"Location": "/target", "Cache-Control": "no-store"})
                return
            if path == "/p301ma0":
                self._send(301, {"Location": "/target", "Cache-Control": "max-age=0"})
                return
            if path == "/form":
                body = (b"<!doctype html><title>form</title>"
                        b"<form id=form method=POST action='/formpost/307/to'>"
                        b"<input name=a value=1></form>")
                self._send(200, {"Content-Type": "text/html"}, body)
                return
            if path.startswith("/formpost/"):
                # /formpost/<code>/<targetpath>
                _, _, code_s, rest = path.split("/", 3)
                self._send(int(code_s), {"Location": "/" + rest})
                return
            self._send(404)

    return Handler


def serve(tag: str = "A", host: str = "127.0.0.1"):
    server = ThreadingHTTPServer((host, 0), make_handler(tag))
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port
