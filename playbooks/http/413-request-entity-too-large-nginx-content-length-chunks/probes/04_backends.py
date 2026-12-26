"""Measure Gunicorn, Uvicorn and FastAPI/Starlette body limits and multipart boundaries.

    python3 probes/04_backends.py    # writes results/04_backends.json
"""
from __future__ import annotations

import http.client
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
BOUNDARY = 1024 * 1024
FIVE_MB = 5 * BOUNDARY
MULTIPART_BOUNDARY = "----tb92boundary"


class Gunicorn:
    def __init__(self) -> None:
        self.port = free_port()
        self.proc = None

    def __enter__(self) -> "Gunicorn":
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", "-b", f"127.0.0.1:{self.port}",
             "--workers", "1", "--worker-class", "sync", "--chdir", str(HERE),
             "wsgi_app:app"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_port(self.port, timeout=8)
        return self

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            time.sleep(0.1)


class Uvicorn:
    def __init__(self, app: str) -> None:
        self.port = free_port()
        self.app = app
        self.proc = None

    def __enter__(self) -> "Uvicorn":
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", f"{self.app}:app", "--host", "127.0.0.1",
             "--port", str(self.port), "--log-level", "warning", "--app-dir", str(HERE)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 8
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health",
                                            timeout=0.5) as response:
                    if response.status == 200:
                        return self
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        raise RuntimeError(f"uvicorn {self.app} did not start")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            time.sleep(0.1)


def post(port: int, path: str, body: bytes, content_type: str | None = None,
         headers: dict | None = None) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        head = dict(headers or {})
        if content_type:
            head["Content-Type"] = content_type
        conn.request("POST", path, body=body, headers=head)
        response = conn.getresponse()
        raw = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(raw.encode()), "body": raw[:160]}
        try:
            payload = json.loads(raw)
            record["received"] = payload.get("received")
            if "detail" in payload:
                record["detail"] = payload["detail"]
            for key in ("field", "upload"):
                if key in payload and isinstance(payload[key], dict):
                    record["file"] = payload[key].get("file")
                    record["bytes_read"] = payload[key].get("bytes")
                    record["rolled"] = payload[key].get("rolled")
        except Exception:                                      # noqa: BLE001
            pass
        return record
    finally:
        conn.close()


def parse(raw: bytes) -> dict:
    text = raw.decode("latin-1", "replace")
    head, _, body = text.partition("\r\n\r\n")
    first = head.split("\r\n")[0] if head else ""
    match = re.match(r"HTTP/\d\.\d (\d{3}) (.*)", first)
    return {"status": int(match.group(1)) if match else None,
            "reason": match.group(2) if match else "", "body": body}


def send_and_read(sock: socket.socket, timeout: float = 3.0) -> bytes:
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


def chunked(port: int, total: int, chunk: int = 65536) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Transfer-Encoding: chunked\r\n\r\n")
    sent = 0
    response = b""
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
            response = got + send_and_read(sock, timeout=1.0)
            bytes_before = sent
            break
    if not response and not client_error:
        try:
            sock.sendall(b"0\r\n\r\n")
            response = send_and_read(sock, timeout=2.0)
        except (BrokenPipeError, ConnectionResetError) as exc:
            client_error = type(exc).__name__
        bytes_before = sent
    sock.close()
    parsed = parse(response) if response else {"status": None, "reason": "", "body": ""}
    record = {"status": parsed["status"], "reason": parsed["reason"],
              "bytes": len(parsed["body"]),
              "bytes_sent_before_response": bytes_before, "total": total,
              "client_error": client_error}
    try:
        payload = json.loads(parsed["body"])
        record["received"] = payload.get("received")
    except Exception:                                          # noqa: BLE001
        record["received"] = None
    return record


def gunicorn_chunked_no_body(port: int, timeout: float = 2.0) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Transfer-Encoding: chunked\r\n\r\n")
    raw = send_and_read(sock, timeout=timeout)
    sock.close()
    parsed = parse(raw) if raw else {"status": None, "reason": "", "body": ""}
    record = {"status": parsed["status"], "reason": parsed["reason"],
              "bytes": len(parsed["body"]), "response_before_body": bool(raw),
              "timeout_ms": int(timeout * 1000), "body": parsed["body"][:160]}
    try:
        record["received"] = json.loads(parsed["body"]).get("received")
    except Exception:                                          # noqa: BLE001
        record["received"] = None
    return record


def multipart_field(value: bytes) -> bytes:
    return (f"--{MULTIPART_BOUNDARY}\r\nContent-Disposition: form-data; name=\"field\"\r\n\r\n"
            .encode() + value + f"\r\n--{MULTIPART_BOUNDARY}--\r\n".encode())


def multipart_file(value: bytes) -> bytes:
    return (f"--{MULTIPART_BOUNDARY}\r\nContent-Disposition: form-data; name=\"upload\"; "
            f"filename=\"a.bin\"\r\nContent-Type: application/octet-stream\r\n\r\n".encode()
            + value + f"\r\n--{MULTIPART_BOUNDARY}--\r\n".encode())


def main() -> None:
    cells: dict[str, dict] = {}
    multipart_type = f"multipart/form-data; boundary={MULTIPART_BOUNDARY}"

    with Gunicorn() as server:
        port = server.port
        cells["gunicorn_cl_1m_plus1"] = repeat(
            lambda: post(port, "/upload", b"x" * (BOUNDARY + 1)), RUNS)
        cells["gunicorn_cl_5m"] = repeat(lambda: post(port, "/upload", b"x" * FIVE_MB), RUNS)
        cells["gunicorn_chunked_no_body"] = repeat(lambda: gunicorn_chunked_no_body(port), RUNS)
        cells["gunicorn_chunked_5m"] = repeat(lambda: chunked(port, FIVE_MB), RUNS)

    with Uvicorn("asgi_app") as server:
        port = server.port
        cells["uvicorn_cl_1m_plus1"] = repeat(
            lambda: post(port, "/upload", b"x" * (BOUNDARY + 1)), RUNS)
        cells["uvicorn_cl_5m"] = repeat(lambda: post(port, "/upload", b"x" * FIVE_MB), RUNS)
        cells["uvicorn_chunked_5m"] = repeat(lambda: chunked(port, FIVE_MB), RUNS)

    with Uvicorn("fastapi_app") as server:
        port = server.port
        cells["fastapi_raw_5m"] = repeat(
            lambda: post(port, "/raw", b"x" * FIVE_MB, "application/octet-stream"), RUNS)
        cells["fastapi_multipart_text_1m"] = repeat(
            lambda: post(port, "/form", multipart_field(b"x" * BOUNDARY), multipart_type), RUNS)
        cells["fastapi_multipart_text_1m_plus1"] = repeat(
            lambda: post(port, "/form", multipart_field(b"x" * (BOUNDARY + 1)),
                         multipart_type), RUNS)
        cells["fastapi_urlencoded_1048571"] = repeat(
            lambda: post(port, "/form", b"field=" + b"x" * (BOUNDARY - 5),
                         "application/x-www-form-urlencoded"), RUNS)
        cells["fastapi_urlencoded_1048572"] = repeat(
            lambda: post(port, "/form", b"field=" + b"x" * (BOUNDARY - 4),
                         "application/x-www-form-urlencoded"), RUNS)
        cells["fastapi_file_1m"] = repeat(
            lambda: post(port, "/form", multipart_file(b"x" * BOUNDARY), multipart_type), RUNS)
        cells["fastapi_file_1m_plus1"] = repeat(
            lambda: post(port, "/form", multipart_file(b"x" * (BOUNDARY + 1)), multipart_type),
            RUNS)
        cells["fastapi_file_5m"] = repeat(
            lambda: post(port, "/form", multipart_file(b"x" * FIVE_MB), multipart_type), RUNS)

    payload = {"meta": {"cells": len(cells), "runs_each": RUNS,
                        "runs_total": len(cells) * RUNS, "servers": 3,
                        "boundary": BOUNDARY, "five_mb": FIVE_MB},
               "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save("04_backends.json", payload)
    for name, cell in cells.items():
        print(f"{name:32} status={cell.get('status')} received={cell.get('received')} "
              f"detail={cell.get('detail','')!r} rolled={cell.get('rolled')} "
              f"sent={cell.get('bytes_sent_before_response')} "
              f"err={cell.get('client_error')!r} ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
