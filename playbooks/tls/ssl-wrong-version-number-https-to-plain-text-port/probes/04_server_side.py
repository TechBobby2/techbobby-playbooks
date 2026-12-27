"""The mirror image: a Python TLS server meeting plain text, and version negotiation.

    python3 probes/04_server_side.py    # writes results/04_server_side.json
"""
from __future__ import annotations

import hashlib
import json
import socket
import ssl
import subprocess
import threading
import time

from common import ROOT, save
from lab import client_context, describe

SANDBOX = ROOT / "sandbox"
CERT = SANDBOX / "cert.pem"
KEY = SANDBOX / "key.pem"
RUNS_EACH = 5


def ensure_cert() -> dict:
    SANDBOX.mkdir(exist_ok=True)
    if not (CERT.exists() and KEY.exists()):
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-keyout", str(KEY),
                        "-out", str(CERT), "-days", "30", "-nodes", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1"],
                       check=True, capture_output=True, text=True)
    info = subprocess.run(["openssl", "x509", "-in", str(CERT), "-noout", "-subject",
                           "-issuer", "-dates", "-fingerprint", "-sha256"],
                          capture_output=True, text=True, check=True).stdout.strip().splitlines()
    fields = {}
    for line in info:
        key, _, value = line.partition("=")
        fields[key.strip()] = value.strip()
    return {
        "subject": fields.get("subject", ""), "issuer": fields.get("issuer", ""),
        "not_before": fields.get("notBefore", ""), "not_after": fields.get("notAfter", ""),
        "sha256_fingerprint": fields.get("sha256 Fingerprint", ""),
        "cert_sha256": hashlib.sha256(CERT.read_bytes()).hexdigest(),
        "cert_bytes": CERT.stat().st_size, "key_bytes": KEY.stat().st_size,
    }


def server_context(*, minimum=None, maximum=None) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(CERT), str(KEY))
    if minimum is not None:
        context.minimum_version = minimum
    if maximum is not None:
        context.maximum_version = maximum
    return context


def run_server(port_box: list[int], result_box: list[dict], *, minimum=None, maximum=None,
               timeout: float = 0.35) -> threading.Thread:
    def serve() -> None:
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port_box.append(server.getsockname()[1])
        server.settimeout(5.0)
        conn, _ = server.accept()
        conn.settimeout(timeout)
        context = server_context(minimum=minimum, maximum=maximum)
        try:
            tls = context.wrap_socket(conn, server_side=True)
        except BaseException as exc:                            # noqa: BLE001 - recorded
            result_box.append({"ok": False, **describe(exc)})
            try:
                conn.close()
            except OSError:
                pass
            server.close()
            return
        record = {"ok": True, "class": None, "reason": None, "library": None, "errno": None,
                  "errno_name": None, "message": "", "code_line": None,
                  "version": tls.version(),
                  "cipher": tls.cipher()[0] if tls.cipher() else None}
        try:
            tls.settimeout(0.3)
            data = tls.recv(4096)
            record["received"] = data[:80].decode("latin-1")
            record["received_bytes"] = len(data)
            if data.startswith(b"GET "):
                tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
        except BaseException as exc:                            # noqa: BLE001
            record["read_error"] = describe(exc)
        try:
            tls.close()
        except OSError:
            pass
        try:
            conn.close()
        except OSError:
            pass
        server.close()
        result_box.append(record)
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return thread


def cell_plain(payload: bytes, *, hold_s: float = 0.0, close_now: bool = False):
    def run() -> dict:
        port_box: list[int] = []
        result_box: list[dict] = []
        thread = run_server(port_box, result_box)
        while not port_box:
            time.sleep(0.001)
        client = socket.create_connection(("127.0.0.1", port_box[0]), timeout=3)
        if close_now:
            client.close()
        else:
            if payload:
                client.sendall(payload)
            if hold_s:
                time.sleep(hold_s)
            client.settimeout(0.5)
            try:
                client.recv(100)
            except OSError:
                pass
            client.close()
        thread.join(timeout=3.0)
        return {"server": result_box[0] if result_box else {"ok": False, "class": "NoResult"},
                "client": {"payload_bytes": len(payload)}}
    return run


def cell_tls(*, client_minimum=None, client_maximum=None, server_minimum=None,
             server_maximum=None):
    def run() -> dict:
        port_box: list[int] = []
        result_box: list[dict] = []
        thread = run_server(port_box, result_box, minimum=server_minimum,
                            maximum=server_maximum)
        while not port_box:
            time.sleep(0.001)
        context = client_context(minimum=client_minimum, maximum=client_maximum)
        client_record: dict = {}
        raw = socket.create_connection(("127.0.0.1", port_box[0]), timeout=3)
        try:
            tls = context.wrap_socket(raw, server_hostname="localhost")
            client_record = {"ok": True, "version": tls.version(),
                             "cipher": tls.cipher()[0] if tls.cipher() else None}
            tls.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
            tls.settimeout(0.5)
            try:
                client_record["response"] = tls.recv(200).decode("latin-1")
            except OSError:
                pass
            tls.close()
        except BaseException as exc:                            # noqa: BLE001
            client_record = {"ok": False, **describe(exc)}
            try:
                raw.close()
            except OSError:
                pass
        thread.join(timeout=3.0)
        return {"server": result_box[0] if result_box else {"ok": False, "class": "NoResult"},
                "client": client_record}
    return run


CELLS = [
    ("server_plain_get", "client sends GET / HTTP/1.1", cell_plain(
        b"GET / HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")),
    ("server_plain_post", "client sends POST /login HTTP/1.1", cell_plain(
        b"POST /login HTTP/1.1\r\nHost: localhost\r\nContent-Length: 0\r\n\r\n")),
    ("server_http_response", "client sends HTTP/1.1 400 Bad Request", cell_plain(
        b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")),
    ("server_ssh_banner", "client sends SSH-2.0-OpenSSH_9.6p1", cell_plain(
        b"SSH-2.0-OpenSSH_9.6p1 Debian-2\r\n")),
    ("server_close_now", "client closes without sending", cell_plain(b"", close_now=True)),
    ("server_silent_350ms", "client sends nothing for 0.6 s", cell_plain(b"", hold_s=0.6)),
    ("server_tls13_client", "TLS client, default context", cell_tls()),
    ("server_tls12_client", "TLS client, maximum_version TLSv1.2",
     cell_tls(client_maximum=ssl.TLSVersion.TLSv1_2)),
    ("server_tls13_client_tls12", "TLS client max TLSv1.2, server min TLSv1.3",
     cell_tls(client_maximum=ssl.TLSVersion.TLSv1_2,
              server_minimum=ssl.TLSVersion.TLSv1_3)),
]


def main() -> None:
    cert = ensure_cert()
    cells: dict[str, dict] = {}
    all_identical = True
    for name, label, fn in CELLS:
        runs = [fn() for _ in range(RUNS_EACH)]
        first = runs[0]
        signature = json.dumps(first, sort_keys=True)
        identical = sum(1 for run in runs if json.dumps(run, sort_keys=True) == signature)
        if identical != RUNS_EACH:
            all_identical = False
        record = {"label": label, "runs": RUNS_EACH, "identical_runs": identical, **first}
        cells[name] = record
        server_outcome = first["server"].get("reason") or first["server"].get("class") or "ok"
        print(f"{name:26s} server={server_outcome:28s} client="
              f"{first['client'].get('reason') or first['client'].get('class') or 'ok'} "
              f"({identical}/{RUNS_EACH})")
    meta = {"cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
            "all_identical": all_identical, "server_timeout_s": 0.35, "cert": cert}
    save("04_server_side.json", {"meta": meta, "cells": cells})
    print(json.dumps({key: meta[key] for key in ("cells", "calls", "all_identical")}, indent=1))


if __name__ == "__main__":
    main()
