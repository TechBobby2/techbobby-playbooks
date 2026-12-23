"""Shared helpers for the article 87 probes: the apps, the server profiles and a raw client."""
from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
APPS = HERE / "apps"
RESULTS = ROOT / "results"

WSGI_APP = '''def app(environ, start_response):
    body = b"ok\\n"
    start_response("200 OK", [("Content-Type", "text/plain"),
                              ("Content-Length", str(len(body)))])
    return [body]
'''

ASGI_APP = '''class App:
    async def __call__(self, scope, receive, send):
        assert scope["type"] == "http"
        await send({"type": "http.response.start", "status": 200,
                    "headers": [(b"content-type", b"text/plain"),
                                (b"content-length", b"3")]})
        await send({"type": "http.response.body", "body": b"ok\\n"})


app = App()
'''

STAR_APP = '''from starlette.applications import Starlette
from starlette.responses import PlainTextResponse
from starlette.routing import Route


async def ok(request):
    return PlainTextResponse("ok\\n")


app = Starlette(routes=[Route("/{tail:path}", ok)])
'''

AIO_APP = '''import asyncio
import json
import sys

from aiohttp import web


async def ok(request):
    return web.Response(text="ok\\n")


app = web.Application()
app.router.add_route("GET", "/{tail:.*}", ok)

if __name__ == "__main__":
    port = int(sys.argv[1])
    kwargs = json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}
    runner = web.AppRunner(app, **kwargs)

    async def main():
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", port)
        await site.start()
        await asyncio.Event().wait()

    asyncio.run(main())
'''

HTTP_APP = '''import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        body = b"ok\\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
'''

APP_SOURCES = {"wsgi_app.py": WSGI_APP, "asgi_app.py": ASGI_APP, "star_app.py": STAR_APP,
               "aio_app.py": AIO_APP, "http_app.py": HTTP_APP}

# name -> (kind, command builder)
PROFILES = {
    "gunicorn": {"label": "gunicorn 27.0.1 sync worker, WSGI",
                 "server": "gunicorn", "args": [], "app": "wsgi_app:app"},
    "gunicorn_uvicorn_worker": {
        "label": "gunicorn 27.0.1 -k uvicorn.workers.UvicornWorker, Starlette",
        "server": "gunicorn", "args": ["-k", "uvicorn.workers.UvicornWorker"],
        "app": "star_app:app"},
    "gunicorn_asgi": {
        "label": "gunicorn 27.0.1 -k asgi, Starlette",
        "server": "gunicorn", "args": ["-k", "asgi"],
        "app": "star_app:app"},
    "uvicorn_h11": {"label": "uvicorn 0.54.0 --http h11, ASGI",
                    "server": "uvicorn", "args": ["--http", "h11"], "app": "asgi_app:app"},
    "uvicorn_httptools": {"label": "uvicorn 0.54.0 --http httptools, ASGI",
                          "server": "uvicorn", "args": ["--http", "httptools"],
                          "app": "asgi_app:app"},
    "aiohttp": {"label": "aiohttp 3.14.5 web.run_app defaults",
                "server": "aiohttp", "args": [], "app": None},
    "http_server": {"label": "http.server ThreadingHTTPServer, HTTP/1.1",
                    "server": "http_server", "args": [], "app": None},
}

DEFAULT_PROFILES = ["gunicorn", "aiohttp", "http_server", "uvicorn_httptools",
                    "gunicorn_uvicorn_worker"]
DIMENSIONS = ["line", "field", "count", "total"]


def write_apps() -> None:
    APPS.mkdir(parents=True, exist_ok=True)
    for name, source in APP_SOURCES.items():
        (APPS / name).write_text(source, encoding="utf-8")


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def command(profile: str, port: int, extra: list[str] | None = None,
            aio_kwargs: dict | None = None) -> list[str]:
    spec = PROFILES[profile]
    server = spec["server"]
    if server == "gunicorn":
        return [sys.executable, "-m", "gunicorn", "--bind", f"127.0.0.1:{port}",
                "--workers", "1", "--log-level", "error"] + spec["args"] + (extra or []) + [spec["app"]]
    if server == "uvicorn":
        return [sys.executable, "-m", "uvicorn", spec["app"], "--host", "127.0.0.1",
                "--port", str(port), "--log-level", "critical"] + (extra or []) + spec["args"]
    if server == "aiohttp":
        tail = [json_dumps(aio_kwargs)] if aio_kwargs else []
        return [sys.executable, str(APPS / "aio_app.py"), str(port)] + tail
    if server == "http_server":
        return [sys.executable, str(APPS / "http_app.py"), str(port)]
    raise KeyError(profile)


def json_dumps(value) -> str:
    import json
    return json.dumps(value)


def wait_up(port: int, proc: subprocess.Popen, timeout: float = 20.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if proc.poll() is not None:
            return False
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return True
        except OSError:
            time.sleep(0.05)
    return False


class Server:
    """Start one server profile on a free loopback port and stop it again."""

    def __init__(self, profile: str, extra: list[str] | None = None,
                 aio_kwargs: dict | None = None):
        write_apps()
        self.profile = profile
        self.port = free_port()
        self.cmd = command(profile, self.port, extra, aio_kwargs)
        env = dict(os.environ, PYTHONPATH=str(APPS))
        log_dir = ROOT / "scratch" / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        self.log_path = log_dir / f"{profile}.log"
        self.log = open(self.log_path, "wb")
        self.proc = subprocess.Popen(self.cmd, cwd=str(APPS), env=env,
                                     stdout=self.log, stderr=self.log)
        if not wait_up(self.port, self.proc):
            self.log.flush()
            out = self.log_path.read_text("utf-8", "replace")[-600:]
            self.stop()
            raise RuntimeError(f"{profile} did not start: {out}")

    def __enter__(self) -> "Server":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
        try:
            self.log.close()
        except OSError:
            pass


# ------------------------------------------------------------------ the raw client

def parse_response(data: bytes) -> dict:
    head, sep, rest = data.partition(b"\r\n\r\n")
    lines = head.split(b"\r\n")
    status = None
    reason = ""
    if lines and lines[0].startswith(b"HTTP/"):
        parts = lines[0].split(b" ", 2)
        if len(parts) > 1 and parts[1].isdigit():
            status = int(parts[1])
        if len(parts) > 2:
            reason = parts[2].decode("latin-1")
    headers = {}
    for line in lines[1:]:
        if b":" in line:
            name, _, value = line.partition(b":")
            headers[name.decode("latin-1").strip().lower()] = value.decode("latin-1").strip()
    return {"status": status, "reason": reason, "headers": headers, "body": rest}


def send_and_read(port: int, payload: bytes, timeout: float = 5.0,
                  extra_read: float = 0.0) -> dict:
    """Send one raw request and read the answer. Reports whether the server closed."""
    result = {"status": None, "reason": "", "headers": {}, "body_head": "",
              "body_bytes": 0, "closed": False, "send_error": None}
    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    except OSError as exc:
        result["send_error"] = type(exc).__name__
        return result
    sock.settimeout(timeout)
    try:
        try:
            sock.sendall(payload)
        except OSError as exc:
            result["send_error"] = type(exc).__name__
        data = b""
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    result["closed"] = True
                    break
                data += chunk
                head, sep, rest = data.partition(b"\r\n\r\n")
                if sep:
                    parsed = parse_response(data)
                    length = parsed["headers"].get("content-length")
                    if length is not None and len(rest) >= int(length):
                        break
                    if length is None and parsed["status"] is not None and rest:
                        break
        except socket.timeout:
            pass
        except OSError:
            pass
        parsed = parse_response(data)
        body = parsed.pop("body")
        result.update(parsed)
        result["body_head"] = " ".join(body[:160].decode("latin-1", "replace").split())
        result["body_bytes"] = len(body)
    finally:
        try:
            sock.close()
        except OSError:
            pass
    return result


# ------------------------------------------------------------------ request builders

def raw_line(path_extra: int) -> bytes:
    """GET <path> HTTP/1.1 with a path of path_extra 'a's after the slash."""
    return ("GET /" + "a" * path_extra + " HTTP/1.1\r\nHost: t\r\n\r\n").encode()


def raw_field(value_len: int, name: str = "X-Test") -> bytes:
    return ("GET / HTTP/1.1\r\nHost: t\r\n" + name + ": " + "a" * value_len + "\r\n\r\n").encode()


def raw_count(extra_headers: int) -> bytes:
    lines = ["GET / HTTP/1.1", "Host: t"] + [f"X-H{i}: v" for i in range(extra_headers)]
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


def raw_total(target: int) -> bytes:
    """Headers of ~1 KB each until the whole request reaches target bytes."""
    lines = ["GET / HTTP/1.1", "Host: t"]
    pad = "a" * 990
    index = 0
    size = sum(len(line) + 2 for line in lines) + 2
    while size < target:
        line = f"X-B{index}: {pad}"
        lines.append(line)
        size += len(line) + 2
        index += 1
    return ("\r\n".join(lines) + "\r\n\r\n").encode()


BUILDERS = {"line": raw_line, "field": raw_field, "count": raw_count, "total": raw_total}


def derived(dimension: str, value: int) -> int:
    """The bytes or count a probe axis value stands for."""
    if dimension == "line":
        return value + 14            # 'GET /' + path + ' HTTP/1.1'
    if dimension == "field":
        return value + 8             # 'X-Test: ' + value
    if dimension == "count":
        return value + 1             # the Host header too
    return value                      # total is already bytes


def status_of(port: int, payload: bytes) -> int | None:
    return send_and_read(port, payload)["status"]


def search_boundary(port: int, dimension: str, lo: int, hi: int) -> dict:
    """Largest axis value that still gets 200; then the first rejection's answer."""
    build = BUILDERS[dimension]
    top = send_and_read(port, build(hi))
    if top["status"] == 200:
        return {"axis": hi, "status": None, "reason": "", "capped": True,
                "ok_status": 200}
    first = send_and_read(port, build(lo))
    if first["status"] != 200:
        return {"axis": None, "status": first["status"], "reason": first["reason"],
                "capped": False, "ok_status": first["status"]}
    ok, bad = lo, hi
    while ok + 1 < bad:
        mid = (ok + bad) // 2
        if status_of(port, build(mid)) == 200:
            ok = mid
        else:
            bad = mid
    reject = send_and_read(port, build(bad))
    return {"axis": ok, "status": reject["status"], "reason": reject["reason"],
            "capped": False, "ok_status": 200}


def drip(port: int, payload: bytes, chunk: int, pause: float = 0.004,
         timeout: float = 5.0) -> dict:
    """Send a request in fixed-size chunks with a pause so each chunk is read separately."""
    result = {"status": None, "reason": "", "body_head": ""}
    sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
    sock.settimeout(timeout)
    try:
        for start in range(0, len(payload), chunk):
            try:
                sock.sendall(payload[start:start + chunk])
            except OSError:
                break
            time.sleep(pause)
        data = b""
        try:
            while True:
                piece = sock.recv(65536)
                if not piece:
                    break
                data += piece
                if b"\r\n\r\n" in data:
                    break
        except (socket.timeout, OSError):
            pass
        parsed = parse_response(data)
        result.update(status=parsed["status"], reason=parsed["reason"],
                      body_head=" ".join(parsed["body"][:120].decode("latin-1").split()))
    finally:
        sock.close()
    return result


def search_drip(port: int, chunk: int, lo: int = 1000, hi: int = 400000) -> int | None:
    """Largest total request size that still gets 200 when sent in `chunk`-byte pieces."""
    if drip(port, raw_total(lo), chunk)["status"] != 200:
        return None
    ok, n = lo, lo
    while n * 2 <= hi and drip(port, raw_total(n * 2), chunk)["status"] == 200:
        ok = n * 2
        n *= 2
    bad = min(n * 2, hi)
    while ok + 1 < bad:
        mid = (ok + bad) // 2
        if drip(port, raw_total(mid), chunk)["status"] == 200:
            ok = mid
        else:
            bad = mid
    return ok
