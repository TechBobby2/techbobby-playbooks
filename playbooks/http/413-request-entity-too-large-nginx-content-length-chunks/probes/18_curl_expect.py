"""Measure whether curl 8.14.1 attaches Expect: 100-continue at 1,048,576 and 1,048,577 bytes.

    python3 probes/18_curl_expect.py    # writes results/18_curl_expect.json

Two servers: a header-capturing HTTP server that records the request headers and answers
100 Continue when Expect is present, and nginx 1.26.3 at the default 1m limit behind the
counting backend. Each of the four cells is repeated 5 times: curl's default request for a
1,048,576-byte and a 1,048,577-byte body against each server.
"""
from __future__ import annotations

import json
import socket
import subprocess
import threading
import time

from common import Backend, Nginx, save

RUNS = 5
BOUNDARY = 1024 * 1024
FORMAT = "%{http_code} %{size_upload} %{exitcode}"


def curl_version() -> str:
    done = subprocess.run(["curl", "--version"], capture_output=True, text=True, timeout=30)
    return done.stdout.splitlines()[0].strip() if done.stdout else ""


class CaptureServer:
    """Records the request header block, answers 100 Continue if Expect is present, drains the
    body and answers 200 with a small JSON body."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.requests: list[dict] = []
        self.stop = False
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def __enter__(self) -> "CaptureServer":
        self.thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.stop = True
        self.thread.join(5)
        self.sock.close()

    def last(self) -> dict:
        return self.requests[-1]

    def _serve(self) -> None:
        while not self.stop:
            try:
                conn, _addr = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                self._handle(conn)
            finally:
                conn.close()

    def _handle(self, conn: socket.socket) -> None:
        conn.settimeout(15)
        data = bytearray()
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                return
            data += chunk
        head, _, rest = bytes(data).partition(b"\r\n\r\n")
        header_text = head.decode("latin-1")
        lines = header_text.split("\r\n")
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                name, value = line.split(":", 1)
                headers[name.strip().lower()] = value.strip()
        length = int(headers.get("content-length", "0") or 0)
        expect = headers.get("expect", "")
        if expect:
            conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
        remaining = max(0, length - len(rest))
        while remaining > 0:
            chunk = conn.recv(65536)
            if not chunk:
                break
            remaining -= len(chunk)
        body = json.dumps({"received": length}).encode()
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                     + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
        self.requests.append({"method": lines[0].split(" ")[0] if lines else "",
                              "expect": expect,
                              "expect_header": bool(expect),
                              "content_length": length,
                              "content_type": headers.get("content-type", "")})


def curl(port: int, size: int) -> dict:
    command = ["curl", "-s", "-o", "/dev/null", "-w", FORMAT, "-X", "POST",
               "--data-binary", "@-", f"http://127.0.0.1:{port}/upload"]
    done = subprocess.run(command, input=b"x" * size, capture_output=True, timeout=60)
    text = done.stdout.decode().strip()
    http_code, size_upload, exitcode = (text.split() + ["", "", ""])[:3]
    return {"http_code": int(http_code) if http_code.isdigit() else None,
            "size_upload": int(size_upload) if size_upload.isdigit() else 0,
            "exitcode": int(exitcode) if exitcode.lstrip("-").isdigit() else None,
            "returncode": done.returncode, "stderr": done.stderr.decode()[:120]}


def expect_cell(capture: CaptureServer, size: int) -> dict:
    result = curl(capture.port, size)
    seen = capture.last()
    record = {"http_code": result["http_code"], "size_upload": result["size_upload"],
              "exitcode": result["exitcode"], "expect_header": seen["expect_header"],
              "expect": seen["expect"], "content_length": seen["content_length"]}
    return record


def main() -> None:
    cells: dict[str, dict] = {}
    with CaptureServer() as capture:
        calls: dict[str, list[dict]] = {}
        for key, size in (("expect_capture_1m", BOUNDARY),
                          ("expect_capture_1m_plus1", BOUNDARY + 1)):
            samples = [expect_cell(capture, size) for _ in range(RUNS)]
            calls[key] = samples
            base = json.dumps(samples[0], sort_keys=True)
            identical = sum(1 for sample in samples if json.dumps(sample, sort_keys=True) == base)
            record = dict(samples[0])
            record["expect_runs"] = sum(1 for sample in samples if sample["expect_header"])
            record["identical_runs"] = identical
            record["runs"] = RUNS
            cells[key] = record
    with Backend() as backend, Nginx(backend.port) as nginx:
        port = nginx.port
        for key, size in (("curl_1m", BOUNDARY), ("curl_1m_plus1", BOUNDARY + 1)):
            samples = [curl(port, size) for _ in range(RUNS)]
            base = json.dumps(samples[0], sort_keys=True)
            identical = sum(1 for sample in samples if json.dumps(sample, sort_keys=True) == base)
            record = dict(samples[0])
            record["identical_runs"] = identical
            record["runs"] = RUNS
            cells[key] = record

    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "curl_version": curl_version(), "boundary": BOUNDARY},
        "cells": cells,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("18_curl_expect.json", payload)
    for name, cell in cells.items():
        print(f"{name:24} http={cell.get('http_code')} upload={cell.get('size_upload')} "
              f"exit={cell.get('exitcode')} expect={cell.get('expect_header', '-')} "
              f"expect_runs={cell.get('expect_runs', '-')} ident={cell.get('identical_runs')}")


if __name__ == "__main__":
    main()
