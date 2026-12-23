"""What each server answers when a request crosses its line, and what happens to the connection."""
from __future__ import annotations

import json
import pathlib
import socket
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402

RUNS = 7

# profile -> dimension -> (method, payload builder name, arg)
CASES = {
    "gunicorn": {"line": ("single", "line", 4090), "field": ("single", "field", 8200),
                 "count": ("single", "count", 101)},
    "aiohttp": {"line": ("single", "line", 8300), "field": ("single", "field", 8300),
                "count": ("single", "count", 130)},
    "http_server": {"line": ("single", "line", 65600), "field": ("single", "field", 65600),
                    "count": ("single", "count", 101)},
    "uvicorn_h11": {"line": ("drip", "line", 30000), "field": ("drip", "field", 30000),
                    "count": ("drip", "count", 2500)},
    "uvicorn_httptools": {"line": ("single", "line", 65600)},
    "gunicorn_uvicorn_worker": {"line": ("single", "line", 65600)},
}


def read_answer(sock: socket.socket, timeout: float = 3.0) -> bytes:
    sock.settimeout(timeout)
    data = b""
    try:
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            data += chunk
            head, sep, rest = data.partition(b"\r\n\r\n")
            if sep:
                parsed = common.parse_response(data)
                length = parsed["headers"].get("content-length")
                if length is not None and len(rest) >= int(length):
                    break
                if length is None:
                    break
    except (socket.timeout, OSError):
        pass
    return data


def probe_once(port: int, method: str, dim: str, arg: int) -> dict:
    payload = common.BUILDERS[dim](arg)
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    try:
        if method == "drip":
            for start in range(0, len(payload), 4096):
                try:
                    sock.sendall(payload[start:start + 4096])
                except OSError:
                    break
                import time
                time.sleep(0.002)
        else:
            try:
                sock.sendall(payload)
            except OSError:
                pass
        data = read_answer(sock)
        parsed = common.parse_response(data)
        body = parsed.pop("body")
        status_line = data.split(b"\r\n", 1)[0].decode("latin-1", "replace") if data else ""
        # Is the connection closed after the answer?
        sock.settimeout(0.3)
        closed = False
        try:
            more = sock.recv(1)
            closed = (more == b"")
        except socket.timeout:
            closed = False
        except OSError:
            closed = True
        second = None
        if not closed:
            try:
                sock.sendall(b"GET / HTTP/1.1\r\nHost: t\r\n\r\n")
                second = common.parse_response(read_answer(sock, 1.5))["status"]
            except OSError:
                second = None
        return {"status": parsed["status"], "reason": parsed["reason"],
                "status_line": status_line,
                "body_head": " ".join(body[:400].decode("latin-1", "replace").split()),
                "body_bytes": len(body),
                "connection_header": parsed["headers"].get("connection", "—"),
                "content_length": parsed["headers"].get("content-length", "—"),
                "closed_after": closed, "second_request_status": second}
    finally:
        sock.close()


def curl_case(port: int) -> dict:
    value = "a" * 8300
    done = subprocess.run(
        ["curl", "-sS", "-o", "/dev/null", "-w", "%{http_code}",
         "-H", f"X-Test: {value}", f"http://127.0.0.1:{port}/"],
        capture_output=True, text=True, timeout=20)
    return {"curl_rc": done.returncode, "curl_http_code": done.stdout.strip(),
            "curl_stderr": done.stderr.strip()[:120]}


def httpx_case(port: int) -> dict:
    import httpx
    with httpx.Client(timeout=10) as client:
        response = client.get(f"http://127.0.0.1:{port}/", headers={"X-Test": "a" * 8300})
        return {"httpx_status": response.status_code, "httpx_len": len(response.content)}


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells = {}
    for profile, cases in CASES.items():
        with common.Server(profile) as server:
            for dim, (method, builder, arg) in cases.items():
                runs = [probe_once(server.port, method, builder, arg) for _ in range(RUNS)]
                first = runs[0]
                identical = sum(1 for run in runs if run == first)
                cells[f"{profile}.{dim}"] = {"profile": profile, "dimension": dim,
                                             "method": method, **first,
                                             "identical_runs": identical}
                print(f"{profile:24s} {dim:5s} {method} status={first['status']} "
                      f"reason={first['reason']!r} conn={first['connection_header']!r} "
                      f"closed={first['closed_after']} second={first['second_request_status']} "
                      f"body={first['body_head'][:70]!r} same={identical}/{RUNS}")
            if profile == "gunicorn":
                clients = {"curl": curl_case(server.port)}
                try:
                    clients.update(httpx_case(server.port))
                except Exception as exc:                         # noqa: BLE001
                    clients["httpx_error"] = f"{type(exc).__name__}: {exc}"
                print("clients:", clients)
    record = {"meta": {"runs_each": RUNS, "cells": len(cells)}, "cells": cells,
              "clients": clients}
    (RESULTS / "05_status.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 05_status.json")


if __name__ == "__main__":
    main()
