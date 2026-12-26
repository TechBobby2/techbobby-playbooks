"""Measure Gunicorn worker classes (sync, gthread, gevent, tornado, uvicorn) on chunked and
Content-Length bodies.

    python3 probes/14_workers.py    # writes results/14_workers.json

Each worker class runs one Gunicorn master with one worker over the same WSGI app
(wsgi_app:app); the uvicorn worker runs over the ASGI app (asgi_app:app). Three cells per
worker class, five runs each: chunked headers only, a full 5 MiB chunked body, and a 5 MiB
Content-Length body. The WSGI app reads CONTENT_LENGTH bytes when the request declares a
length and otherwise calls wsgi.input.read() to EOF, which Gunicorn 27.0.1 serves through
ChunkedReader for Transfer-Encoding: chunked.
"""
from __future__ import annotations

import http.client
import importlib
import json
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.request

from common import free_port, repeat, save, wait_port

HERE = pathlib.Path(__file__).resolve().parent
RUNS = 5
FIVE_MB = 5 * 1024 * 1024

WORKERS = [
    ("sync", "gunicorn.workers.sync.SyncWorker", "wsgi_app:app"),
    ("gthread", "gunicorn.workers.gthread.ThreadWorker", "wsgi_app:app"),
    ("gevent", "gunicorn.workers.ggevent.GeventWorker", "wsgi_app:app"),
    ("tornado", "gunicorn.workers.gtornado.TornadoWorker", "wsgi_app:app"),
    ("uvicorn", "uvicorn.workers.UvicornWorker", "asgi_app:app"),
]

OPTIONAL = ("gevent", "tornado", "uvicorn", "eventlet")


def installed_version(name: str) -> str | None:
    try:
        module = importlib.import_module(name)
    except Exception:                                          # noqa: BLE001
        return None
    return getattr(module, "__version__", None) or getattr(module, "version", "unknown")


class Gunicorn:
    def __init__(self, worker_class: str, app: str) -> None:
        self.port = free_port()
        self.worker_class = worker_class
        self.app = app
        self.proc = None

    def __enter__(self) -> "Gunicorn":
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", "-b", f"127.0.0.1:{self.port}",
             "--workers", "1", "--worker-class", self.worker_class, "--chdir", str(HERE),
             self.app], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_port(self.port, timeout=10)
        self._wait_ready()
        return self

    def _wait_ready(self) -> None:
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health",
                                            timeout=1) as response:
                    if response.status == 200:
                        return
            except Exception:                                  # noqa: BLE001
                # wsgi_app has no /health and answers 404, which is still ready
                pass
            try:
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=1)
                conn.request("GET", "/health")
                conn.getresponse().read()
                conn.close()
                return
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        raise RuntimeError(f"{self.worker_class} did not start")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            time.sleep(0.2)


def parse(raw: bytes) -> dict:
    text = raw.decode("latin-1", "replace")
    head, _, body = text.partition("\r\n\r\n")
    first = head.split("\r\n")[0] if head else ""
    match = re.match(r"HTTP/\d\.\d (\d{3}) (.*)", first)
    server = ""
    for line in head.split("\r\n")[1:]:
        if line.lower().startswith("server:"):
            server = line.split(":", 1)[1].strip()
    return {"status": int(match.group(1)) if match else None,
            "reason": match.group(2) if match else "", "server": server, "body": body}


def send_and_read(sock: socket.socket, timeout: float = 2.0) -> bytes:
    sock.settimeout(timeout)
    data = bytearray()
    while True:
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        data += chunk
        head, sep, body = bytes(data).partition(b"\r\n\r\n")
        if sep:
            match = re.search(rb"content-length:\s*(\d+)", head, re.I)
            if match and len(body) >= int(match.group(1)):
                break
    return bytes(data)


def chunked_headers_only(port: int, timeout: float = 2.0) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Transfer-Encoding: chunked\r\n\r\n")
    raw = send_and_read(sock, timeout=timeout)
    sock.close()
    parsed = parse(raw) if raw else {"status": None, "reason": "", "server": "", "body": ""}
    record = {"status": parsed["status"], "reason": parsed["reason"],
              "server": parsed["server"], "response_before_body": bool(raw),
              "bytes": len(parsed["body"])}
    try:
        record["received"] = json.loads(parsed["body"]).get("received")
    except Exception:                                          # noqa: BLE001
        record["received"] = None
    return record


def chunked_full(port: int, total: int = FIVE_MB, chunk: int = 65536) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Transfer-Encoding: chunked\r\n\r\n")
    sock.settimeout(0.05)
    try:
        early = sock.recv(65536)
    except socket.timeout:
        early = b""
    if early:
        raw = early + send_and_read(sock, timeout=2.0)
        bytes_before = 0
    else:
        sent = 0
        raw = b""
        bytes_before = None
        client_error = ""
        while sent < total:
            part = b"x" * min(chunk, total - sent)
            try:
                sock.sendall(f"{len(part):x}\r\n".encode() + part + b"\r\n")
            except (BrokenPipeError, ConnectionResetError) as exc:
                client_error = type(exc).__name__
                break
            sent += len(part)
            sock.settimeout(0.05)
            try:
                got = sock.recv(65536)
            except socket.timeout:
                got = b""
            if got:
                raw = got + send_and_read(sock, timeout=1.0)
                bytes_before = sent
                break
        if not raw and not client_error:
            try:
                sock.sendall(b"0\r\n\r\n")
                raw = send_and_read(sock, timeout=2.0)
            except (BrokenPipeError, ConnectionResetError) as exc:
                client_error = type(exc).__name__
            bytes_before = sent
        if client_error:
            record_error = client_error
        else:
            record_error = ""
        sock.close()
        parsed = parse(raw) if raw else {"status": None, "reason": "", "server": "", "body": ""}
        record = {"status": parsed["status"], "reason": parsed["reason"],
                  "server": parsed["server"], "bytes": len(parsed["body"]),
                  "bytes_sent_before_response": bytes_before, "total": total,
                  "client_error": record_error}
        try:
            record["received"] = json.loads(parsed["body"]).get("received")
        except Exception:                                      # noqa: BLE001
            record["received"] = None
        return record
    sock.close()
    parsed = parse(raw)
    record = {"status": parsed["status"], "reason": parsed["reason"],
              "server": parsed["server"], "bytes": len(parsed["body"]),
              "bytes_sent_before_response": bytes_before, "total": total,
              "client_error": ""}
    try:
        record["received"] = json.loads(parsed["body"]).get("received")
    except Exception:                                          # noqa: BLE001
        record["received"] = None
    return record


def post_cl(port: int, body: bytes) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("POST", "/upload", body=body)
        response = conn.getresponse()
        raw = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(raw.encode()), "server": response.getheader("Server", "")}
        try:
            record["received"] = json.loads(raw).get("received")
        except Exception:                                      # noqa: BLE001
            record["received"] = None
        return record
    finally:
        conn.close()


def main() -> None:
    cells: dict[str, dict] = {}
    workers: dict[str, dict] = {}
    for label, worker_class, app in WORKERS:
        with Gunicorn(worker_class, app) as server:
            port = server.port
            chunked_cells = {
                "chunked_headers_only": repeat(lambda: chunked_headers_only(port), RUNS),
                "chunked_5m": repeat(lambda: chunked_full(port, FIVE_MB), RUNS),
                "cl_5m": repeat(lambda: post_cl(port, b"x" * FIVE_MB), RUNS),
            }
            for name, cell in chunked_cells.items():
                cells[f"{label}_{name}"] = cell
            workers[label] = {"worker_class": worker_class, "app": app,
                              "chunked_headers_only": chunked_cells["chunked_headers_only"],
                              "chunked_5m": chunked_cells["chunked_5m"],
                              "cl_5m": chunked_cells["cl_5m"]}
    payload = {
        "meta": {"workers": len(WORKERS), "cells": len(cells), "runs_each": RUNS,
                 "runs_total": len(cells) * RUNS, "five_mb": FIVE_MB,
                 "gunicorn": installed_version("gunicorn"),
                 "wsgi_read": "CONTENT_LENGTH bytes when declared, else wsgi.input.read() to EOF",
                 "chunked_reader": "gunicorn.http.body.ChunkedReader",
                 "versions": {name: installed_version(name) for name in OPTIONAL},
                 "not_installed": [name for name in OPTIONAL if installed_version(name) is None]},
        "workers": workers,
        "cells": cells,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("14_workers.json", payload)
    for name, cell in cells.items():
        print(f"{name:34} status={cell.get('status')} received={cell.get('received')} "
              f"early={cell.get('response_before_body', cell.get('bytes_sent_before_response'))} "
              f"ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
