"""Measure nginx 1.26.3 client_max_body_size behaviour: Content-Length, chunked, Expect.

    python3 probes/02_nginx.py    # writes results/02_nginx.json
"""
from __future__ import annotations

import http.client
import json
import re
import socket
import time

from common import Backend, Nginx, repeat, save

RUNS = 5
BOUNDARY = 1024 * 1024


def parse_response(raw: bytes) -> dict:
    text = raw.decode("latin-1", "replace")
    head, _, body = text.partition("\r\n\r\n")
    lines = head.split("\r\n")
    first = lines[0] if lines else ""
    match = re.match(r"HTTP/\d\.\d (\d{3}) (.*)", first)
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            headers[key.strip().lower()] = value.strip()
    return {"status_line": first,
            "status": int(match.group(1)) if match else None,
            "reason": match.group(2) if match else "",
            "headers": headers, "body": body}


def title_of(body: str) -> str:
    match = re.search(r"<title>(.*?)</title>", body, re.S)
    return match.group(1) if match else ""


def cl_post(port: int, size: int, headers: dict | None = None, backend: Backend | None = None,
            reset: bool = True) -> dict:
    if backend and reset:
        backend.reset()
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("POST", "/upload", body=b"x" * size, headers=headers or {})
        response = conn.getresponse()
        body = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(body.encode()), "body_title": title_of(body),
                  "content_type": response.getheader("Content-Type", ""),
                  "connection": response.getheader("Connection", ""),
                  "body": body if len(body) < 160 else body[:160]}
        try:
            payload = json.loads(body)
            record["received"] = payload.get("received")
            record["cl"] = payload.get("content_length")
            record["te"] = payload.get("transfer_encoding")
        except (json.JSONDecodeError, AttributeError):
            record["received"] = None
        record["backend_hits"] = backend.hits() if backend else None
        return record
    except Exception as exc:                                   # noqa: BLE001
        return {"error": type(exc).__name__ + ": " + str(exc)[:120],
                "backend_hits": backend.hits() if backend else None}
    finally:
        conn.close()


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


def header_only(port: int, size: int, expect: str | None = None) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    headers = f"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {size}\r\n"
    if expect:
        headers += f"Expect: {expect}\r\n"
    headers += "\r\n"
    sock.sendall(headers.encode())
    raw = send_and_read(sock, timeout=2.0)
    sock.close()
    parsed = parse_response(raw)
    return {"status": parsed["status"], "status_line": parsed["status_line"],
            "reason": parsed["reason"], "bytes": len(parsed["body"]),
            "body_title": title_of(parsed["body"]), "got_100": "100 Continue" in raw.decode("latin-1"),
            "body_sent": 0}


def read_first_response(sock: socket.socket, timeout: float = 2.0) -> bytes:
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
        if b"\r\n\r\n" in data:
            break
    return bytes(data)


def expect_small(port: int, size: int = 5) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall((f"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: {size}\r\n"
                  "Expect: 100-continue\r\n\r\n").encode())
    first = read_first_response(sock, timeout=2.0)
    sock.sendall(b"x" * size)
    second = send_and_read(sock, timeout=2.0)
    sock.close()
    parsed = parse_response(second)
    url = None
    try:
        url = json.loads(parsed["body"]).get("received")
    except Exception:                                          # noqa: BLE001
        pass
    return {"first_line": first.decode("latin-1").splitlines()[0] if first else "",
            "got_100": "100 Continue" in first.decode("latin-1"),
            "status": parsed["status"], "reason": parsed["reason"],
            "bytes": len(parsed["body"]), "received": url}


def chunked(port: int, total: int, chunk: int = 65536) -> dict:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(b"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                 b"Transfer-Encoding: chunked\r\n\r\n")
    sock.settimeout(0.05)
    try:
        early = sock.recv(4096)
    except socket.timeout:
        early = b""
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
    parsed = parse_response(response)
    record = {"status": parsed["status"], "reason": parsed["reason"],
              "bytes": len(parsed["body"]), "body_title": title_of(parsed["body"]),
              "bytes_sent_before_response": bytes_before, "total": total,
              "early_before_chunks": bool(early)}
    try:
        record["received"] = json.loads(parsed["body"]).get("received")
    except Exception:                                          # noqa: BLE001
        record["received"] = None
    return record


def first_match(text: str, pattern: str) -> str:
    match = re.search(pattern, text)
    return " ".join(match.group(0).split()) if match else ""


def main() -> None:
    cells: dict[str, dict] = {}
    logs: dict[str, str] = {}
    with Backend() as backend:
        # default 1m
        with Nginx(backend.port) as nginx:
            cells["cl_1m_default"] = repeat(
                lambda: cl_post(nginx.port, BOUNDARY, backend=backend), RUNS)
            cells["cl_1m_plus1_default"] = repeat(
                lambda: cl_post(nginx.port, BOUNDARY + 1, backend=backend), RUNS)
            cells["cl_2m_default"] = repeat(
                lambda: cl_post(nginx.port, 2 * BOUNDARY, backend=backend), RUNS)
            cells["chunked_1m_default"] = repeat(lambda: chunked(nginx.port, BOUNDARY), RUNS)
            cells["chunked_1m_plus1_default"] = repeat(
                lambda: chunked(nginx.port, BOUNDARY + 1), RUNS)
            cells["chunked_2m_default"] = repeat(lambda: chunked(nginx.port, 2 * BOUNDARY), RUNS)
            cells["header_only_2m_default"] = repeat(
                lambda: header_only(nginx.port, 2 * BOUNDARY), RUNS)
            cells["expect_2m_default"] = repeat(
                lambda: header_only(nginx.port, 2 * BOUNDARY, "100-continue"), RUNS)
            cells["expect_5_default"] = repeat(lambda: expect_small(nginx.port, 5), RUNS)
            log = nginx.log_text()
            logs["too_large_body"] = first_match(
                log, r"client intended to send too large body: \d+ bytes")
            chunked_matches = re.findall(
                r"client intended to send too large chunked body: \d+\+\d+ bytes", log)
            logs["too_large_chunked_unique"] = " | ".join(dict.fromkeys(chunked_matches))
            logs["too_large_chunked_2m"] = next(
                (m for m in chunked_matches if m.endswith("+65536 bytes")), "")
            logs["temp_file"] = "a client request body is buffered to a temporary file" \
                if "a client request body is buffered to a temporary file" in log else ""

        # 2m configured limit
        with Nginx(backend.port, server_conf="client_max_body_size 2m;") as nginx:
            cells["cl_2m_limit_2m"] = repeat(
                lambda: cl_post(nginx.port, 2 * BOUNDARY, backend=backend), RUNS)
            cells["cl_2m_plus1_limit_2m"] = repeat(
                lambda: cl_post(nginx.port, 2 * BOUNDARY + 1, backend=backend), RUNS)

        # 0 disables checking
        with Nginx(backend.port, server_conf="client_max_body_size 0;") as nginx:
            cells["cl_4m_limit_0"] = repeat(
                lambda: cl_post(nginx.port, 4 * BOUNDARY, backend=backend), RUNS)

        # 25m in the location block: the 1 MiB + 1 body the default refuses is accepted
        with Nginx(backend.port, loc="client_max_body_size 25m;") as nginx:
            cells["cl_1m_plus1_loc_25m"] = repeat(
                lambda: cl_post(nginx.port, BOUNDARY + 1, backend=backend), RUNS)

        # proxy_request_buffering off
        with Nginx(backend.port, loc="proxy_request_buffering off;") as nginx:
            cells["buffering_off_1m_plus1"] = repeat(
                lambda: cl_post(nginx.port, BOUNDARY + 1, backend=backend), RUNS)

        # custom JSON error page
        with Nginx(backend.port,
                   server_conf="client_max_body_size 1m; error_page 413 = @too_large;") as nginx:
            cells["error_page_json"] = repeat(
                lambda: cl_post(nginx.port, BOUNDARY + 1, backend=backend), RUNS)

    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "configs": 6, "boundary": BOUNDARY},
        "cells": cells, "logs": logs,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("02_nginx.json", payload)
    for name, cell in cells.items():
        print(f"{name:28} status={cell.get('status')} reason={cell.get('reason')!r:32} "
              f"bytes={cell.get('bytes')} hits={cell.get('backend_hits')} "
              f"sent={cell.get('bytes_sent_before_response')} ident={cell['identical_runs']}/{RUNS}")
    print("logs:", logs)


if __name__ == "__main__":
    main()
