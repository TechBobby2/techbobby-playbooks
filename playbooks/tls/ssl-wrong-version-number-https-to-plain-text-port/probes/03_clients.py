"""Ten TLS clients against the same plain-HTTP greeting, five runs each.

    python3 probes/03_clients.py    # writes results/03_clients.json
"""
from __future__ import annotations

import asyncio
import http.client
import json
import re
import socket
import ssl
import subprocess
import urllib.error
import urllib.request

from common import save
from lab import Lab, client_context, describe

NGINX_497 = (
    b"HTTP/1.1 400 Bad Request\r\nServer: nginx\r\nContent-Type: text/html\r\n"
    b"Connection: close\r\n\r\n<html><head><title>400 The plain HTTP request was sent to "
    b"HTTPS port</title></head></html>"
)
RUNS_EACH = 5
OSSL_STDERR = re.compile(
    r"^[0-9A-F]+:error:([0-9A-F]+):([^:]+):([^:]*):([^:]+):(.*?):(\d+):?$")
HANDSHAKE_BYTES = re.compile(r"SSL handshake has read (\d+) bytes and written (\d+) bytes")


def clean(text: str, port: int) -> str:
    text = text.replace(str(port), "<port>")
    return " ".join(text.split())[:400]


def cell_ssl_wrap(port: int) -> dict:
    context = client_context()
    raw = socket.create_connection(("127.0.0.1", port), timeout=3)
    try:
        context.wrap_socket(raw, server_hostname="tls.test")
    except Exception as exc:                                    # noqa: BLE001 - recorded
        raw.close()
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        return record
    return {"ok": True, "outcome": "ok"}


def cell_ssl_verified(port: int) -> dict:
    context = client_context(verify=True)
    raw = socket.create_connection(("127.0.0.1", port), timeout=3)
    try:
        context.wrap_socket(raw, server_hostname="localhost")
    except Exception as exc:                                    # noqa: BLE001
        raw.close()
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        return record
    return {"ok": True, "outcome": "ok"}


def cell_ssl_tls13_only(port: int) -> dict:
    context = client_context(minimum=ssl.TLSVersion.TLSv1_3)
    raw = socket.create_connection(("127.0.0.1", port), timeout=3)
    try:
        context.wrap_socket(raw, server_hostname="tls.test")
    except Exception as exc:                                    # noqa: BLE001
        raw.close()
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        return record
    return {"ok": True, "outcome": "ok"}


def cell_http_client(port: int) -> dict:
    conn = http.client.HTTPSConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", "/")
    except Exception as exc:                                    # noqa: BLE001
        conn.close()
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        return record
    return {"ok": True, "outcome": "ok"}


def cell_urllib(port: int) -> dict:
    try:
        urllib.request.urlopen(f"https://127.0.0.1:{port}/", timeout=3)
    except urllib.error.URLError as exc:
        inner = exc.reason
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        record["nested_class"] = type(inner).__name__
        record["nested_module"] = type(inner).__module__
        record["nested_message"] = clean(str(inner), port)
        record["nested_reason"] = getattr(inner, "reason", None)
        record["nested_errno"] = getattr(inner, "errno", None)
        record["outcome"] = getattr(inner, "reason", None) or record["outcome"]
        return record
    except Exception as exc:                                    # noqa: BLE001
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        return record
    return {"ok": True, "outcome": "ok"}


def cell_requests(port: int) -> dict:
    import requests
    try:
        requests.get(f"https://127.0.0.1:{port}/", timeout=3, verify=False)
    except Exception as exc:                                    # noqa: BLE001
        record = describe(exc)
        record["message"] = clean(str(exc), port)
        record["class"] = type(exc).__name__
        record["module"] = type(exc).__module__
        match = re.search(r"\[SSL: ([A-Z0-9_]+)\]", str(exc))
        record["reason_from_message"] = match.group(1) if match else None
        record["outcome"] = match.group(1) if match else type(exc).__name__
        return record
    return {"ok": True, "outcome": "ok"}


def cell_httpx(port: int) -> dict:
    import httpx
    try:
        httpx.get(f"https://127.0.0.1:{port}/", timeout=3, verify=False)
    except Exception as exc:                                    # noqa: BLE001
        record = describe(exc)
        record["message"] = clean(str(exc), port)
        record["class"] = type(exc).__name__
        record["module"] = type(exc).__module__
        match = re.search(r"\[SSL: ([A-Z0-9_]+)\]", str(exc))
        record["reason_from_message"] = match.group(1) if match else None
        record["outcome"] = match.group(1) if match else type(exc).__name__
        return record
    return {"ok": True, "outcome": "ok"}


def cell_asyncio(port: int) -> dict:
    async def connect():
        context = client_context()
        await asyncio.open_connection("127.0.0.1", port, ssl=context,
                                      server_hostname="tls.test")
    try:
        asyncio.run(connect())
    except Exception as exc:                                    # noqa: BLE001
        record = describe(exc)
        record["message"] = clean(record["message"], port)
        return record
    return {"ok": True, "outcome": "ok"}


def cell_curl(port: int) -> dict:
    done = subprocess.run(["curl", "-sS", "-m", "5", f"https://127.0.0.1:{port}/"],
                          capture_output=True, text=True, timeout=20)
    stderr = done.stderr.strip()
    record = {"ok": False, "class": "curl", "module": "cli", "exit_code": done.returncode,
              "stderr": clean(stderr, port), "stdout": done.stdout.strip()[:200],
              "message": clean(stderr, port),
              "reason": "WRONG_VERSION_NUMBER" if "wrong version number" in stderr else None,
              "outcome": "WRONG_VERSION_NUMBER" if "wrong version number" in stderr else "other"}
    match = re.search(r"curl: \((\d+)\)", stderr)
    record["curl_code"] = int(match.group(1)) if match else None
    match = re.search(r"error:([0-9A-F]+):", stderr)
    record["error_code"] = match.group(1) if match else None
    return record


def cell_openssl(port: int) -> dict:
    done = subprocess.run(["openssl", "s_client", "-connect", f"127.0.0.1:{port}",
                           "-servername", "tls.test"], input="", capture_output=True,
                          text=True, timeout=20)
    stderr = done.stderr.strip().splitlines()
    error_lines = [line for line in stderr if ":error:" in line]
    error_line = error_lines[0] if error_lines else ""
    record = {"ok": False, "class": "openssl", "module": "cli", "exit_code": done.returncode,
              "stderr_first": clean(stderr[0] if stderr else "", port),
              "raw_error_line": clean(error_line, port),
              "message": clean(error_line, port), "stderr_lines": len(stderr)}
    match = OSSL_STDERR.search(error_line.strip())
    if match:
        record.update({"error_code": match.group(1), "library_name": match.group(2),
                       "function": match.group(3), "reason_text": match.group(4),
                       "source_file": match.group(5), "source_line": int(match.group(6))})
        record["message"] = (f"error:{match.group(1)}:{match.group(2)}:{match.group(3)}:"
                             f"{match.group(4)}:{match.group(5)}:{match.group(6)}")
    match = HANDSHAKE_BYTES.search(done.stdout)
    if match:
        record["handshake_read_bytes"] = int(match.group(1))
        record["handshake_written_bytes"] = int(match.group(2))
    record["reason"] = "WRONG_VERSION_NUMBER" if record.get("error_code") == "0A00010B" else None
    record["outcome"] = "WRONG_VERSION_NUMBER" if record.get("error_code") == "0A00010B" else "other"
    return record


CELLS = [
    ("ssl_wrap_socket", "ssl.SSLContext.wrap_socket(), verify off", cell_ssl_wrap),
    ("ssl_verified", "ssl.create_default_context(), verify on", cell_ssl_verified),
    ("ssl_tls13_only", "SSLContext minimum_version TLSv1.3", cell_ssl_tls13_only),
    ("http_client", "http.client.HTTPSConnection", cell_http_client),
    ("urllib", "urllib.request.urlopen", cell_urllib),
    ("requests", "requests.get", cell_requests),
    ("httpx", "httpx.get", cell_httpx),
    ("asyncio", "asyncio.open_connection(ssl=...)", cell_asyncio),
    ("curl_cli", "curl -sS -m 5 https://127.0.0.1:port/", cell_curl),
    ("openssl_s_client", "openssl s_client -connect 127.0.0.1:port", cell_openssl),
]


def main() -> None:
    cells: dict[str, dict] = {}
    all_identical = True
    for name, label, fn in CELLS:
        runs = []
        for _ in range(RUNS_EACH):
            with Lab(NGINX_497) as lab:
                runs.append(fn(lab.port))
        first = runs[0]
        signature_keys = ("ok", "class", "message", "reason", "library", "errno",
                          "exit_code", "error_code", "nested_class", "nested_reason")
        signature = json.dumps({key: first.get(key) for key in signature_keys}, sort_keys=True)
        identical = 0
        for run in runs:
            other = json.dumps({key: run.get(key) for key in signature_keys}, sort_keys=True)
            if other == signature:
                identical += 1
        if identical != RUNS_EACH:
            all_identical = False
        record = {"label": label, "runs": RUNS_EACH, "identical_runs": identical, **first}
        cells[name] = record
        print(f"{name:18s} {first.get('outcome'):32s} class={first.get('class')!s:18s} "
              f"rc={first.get('exit_code')} {identical}/{RUNS_EACH}")
    meta = {"cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
            "all_identical": all_identical, "greeting": "http_400_nginx"}
    save("03_clients.json", {"meta": meta, "cells": cells})
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
