"""Measure aiohttp 3.14.5 client_max_size: Content-Length, chunked, no-read handler, 0.

    python3 probes/03_aiohttp.py    # writes results/03_aiohttp.json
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

from common import free_port, repeat, save

HERE = pathlib.Path(__file__).resolve().parent
APP = HERE / "aiohttp_app.py"
RUNS = 5
BOUNDARY = 1024 * 1024


def parse(raw: bytes) -> dict:
    text = raw.decode("latin-1", "replace")
    head, _, body = text.partition("\r\n\r\n")
    first = head.split("\r\n")[0] if head else ""
    match = re.match(r"HTTP/\d\.\d (\d{3}) (.*)", first)
    return {"status_line": first,
            "status": int(match.group(1)) if match else None,
            "reason": match.group(2) if match else "",
            "body": body}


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
            if b"100 Continue" in head:
                break
    return bytes(data)


class AiohttpServer:
    def __init__(self, max_size: int = BOUNDARY, mode: str = "read") -> None:
        self.port = free_port()
        self.max_size = max_size
        self.mode = mode
        self.proc = None

    def __enter__(self) -> "AiohttpServer":
        self.proc = subprocess.Popen(
            [sys.executable, str(APP), str(self.port), str(self.max_size), self.mode],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 6
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health",
                                            timeout=0.5) as response:
                    if response.status == 200:
                        return self
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        raise RuntimeError("aiohttp server did not start")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def post(port: int, size: int, headers: dict | None = None) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("POST", "/upload", body=b"x" * size, headers=headers or {})
        response = conn.getresponse()
        body = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(body.encode()), "body": body[:160]}
        try:
            payload = json.loads(body)
            record["received"] = payload.get("received")
            record["noread"] = payload.get("noread", False)
        except Exception:                                      # noqa: BLE001
            record["received"] = None
        return record
    finally:
        conn.close()


def chunked(port: int, total: int, chunk: int = 65536) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Transfer-Encoding: chunked\r\n\r\n")
    sent = 0
    response = b""
    bytes_before = None
    while sent < total:
        part = b"x" * min(chunk, total - sent)
        sock.sendall(f"{len(part):x}\r\n".encode() + part + b"\r\n")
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
    if not response:
        sock.sendall(b"0\r\n\r\n")
        response = send_and_read(sock, timeout=2.0)
        bytes_before = sent
    sock.close()
    parsed = parse(response)
    record = {"status": parsed["status"], "reason": parsed["reason"],
              "bytes": len(parsed["body"]), "body": parsed["body"][:160],
              "bytes_sent_before_response": bytes_before, "total": total}
    try:
        record["received"] = json.loads(parsed["body"]).get("received")
    except Exception:                                          # noqa: BLE001
        record["received"] = None
    return record


def header_only(port: int, size: int, timeout: float = 0.5) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall((f"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {size}\r\n"
                  "\r\n").encode())
    sock.settimeout(timeout)
    try:
        data = sock.recv(4096)
        responded = bool(data)
    except socket.timeout:
        data = b""
        responded = False
    sock.close()
    return {"responded_within_500ms": responded, "response_bytes": len(data),
            "timeout_ms": int(timeout * 1000)}


def expect_2m(port: int, size: int = 2 * BOUNDARY) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall((f"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {size}\r\n"
                  "Expect: 100-continue\r\n\r\n").encode())
    sock.settimeout(2.0)
    first = sock.recv(4096)
    got_100 = "100 Continue" in first.decode("latin-1")
    if got_100:
        sock.sendall(b"x" * size)
        raw = send_and_read(sock, timeout=2.0)
    else:
        raw = first
    sock.close()
    parsed = parse(raw)
    return {"status": parsed["status"], "reason": parsed["reason"],
            "got_100": got_100, "body": parsed["body"][:160] if parsed["body"] else ""}


def main() -> None:
    cells: dict[str, dict] = {}
    with AiohttpServer(BOUNDARY, "read") as server:
        port = server.port
        cells["cl_1m_default"] = repeat(lambda: post(port, BOUNDARY), RUNS)
        cells["cl_1m_plus1_default"] = repeat(lambda: post(port, BOUNDARY + 1), RUNS)
        cells["chunked_1m_default"] = repeat(lambda: chunked(port, BOUNDARY), RUNS)
        cells["chunked_1m_plus1_default"] = repeat(lambda: chunked(port, BOUNDARY + 1), RUNS)
        cells["header_only_2m_default"] = repeat(lambda: header_only(port, 2 * BOUNDARY), RUNS)
        cells["expect_2m_default"] = repeat(lambda: expect_2m(port, 2 * BOUNDARY), RUNS)
    with AiohttpServer(BOUNDARY, "noread") as server:
        port = server.port
        cells["noread_cl_2m_default"] = repeat(lambda: post(port, 2 * BOUNDARY), RUNS)
        cells["noread_chunked_2m_default"] = repeat(lambda: chunked(port, 2 * BOUNDARY), RUNS)
    with AiohttpServer(1024, "read") as server:
        port = server.port
        cells["cl_1024_limit_1024"] = repeat(lambda: post(port, 1024), RUNS)
        cells["cl_1025_limit_1024"] = repeat(lambda: post(port, 1025), RUNS)
    with AiohttpServer(0, "read") as server:
        port = server.port
        cells["cl_4m_limit_0"] = repeat(lambda: post(port, 4 * BOUNDARY), RUNS)

    payload = {"meta": {"cells": len(cells), "runs_each": RUNS,
                        "runs_total": len(cells) * RUNS, "configs": 4,
                        "default_client_max_size": BOUNDARY},
               "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save("03_aiohttp.json", payload)
    for name, cell in cells.items():
        print(f"{name:28} status={cell.get('status')} reason={cell.get('reason')!r:30} "
              f"body={cell.get('body','')[:58]!r} sent={cell.get('bytes_sent_before_response')} "
              f"ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
