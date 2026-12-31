#!/usr/bin/env python3
"""recv_wait(ss, timeout=0.3) against a TLS 1.2 record dripped one byte every 50 ms.

A loopback proxy forwards the 129-byte TLS 1.2 record carrying 100 bytes of data one byte
at a time, waiting 50 ms between bytes. Every byte makes select() report the socket
readable, while recv() still raises SSLWantReadError until the whole record has arrived.

    deadline  snippet_select.recv_wait: deadline = time.monotonic() + timeout
    reset     a control that hands select() the whole timeout on every pass

The driver records how long the call took and how it ended.
"""
from __future__ import annotations

import json
import select
import socket
import ssl
import sys
import threading
import time

import snippet_select
from tlspair import make_contexts

PAYLOAD = 100
DRIP_MS = 50
TIMEOUT = 0.3


def recv_wait_reset(ss, timeout=1.0):
    while True:
        try:
            return ss.recv(64)
        except ssl.SSLWantReadError:
            if not select.select([ss], [], [], timeout)[0]:
                raise TimeoutError("no data before the select timeout")


def run(mode: str) -> dict:
    if mode not in ("deadline", "reset"):
        raise SystemExit(f"unknown mode {mode!r}")
    server_ctx, client_ctx = make_contexts(ssl.TLSVersion.TLSv1_2)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    prx = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    prx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    prx.bind(("127.0.0.1", 0))
    prx.listen(1)
    drip = threading.Event()
    stop = threading.Event()
    done = threading.Event()
    info: dict = {}

    def server() -> None:
        try:
            conn, _ = srv.accept()
            ss = server_ctx.wrap_socket(conn, server_side=True)
            ss.recv(16)
            ss.sendall(b"A" * PAYLOAD)
            done.wait(30)
            ss.close()
        except OSError:
            pass

    def proxy() -> None:
        try:
            c, _ = prx.accept()
            u = socket.create_connection(srv.getsockname())
        except OSError:
            return

        def upstream() -> None:
            try:
                while True:
                    data = c.recv(65536)
                    if not data:
                        break
                    u.sendall(data)
            except OSError:
                pass

        def downstream() -> None:
            dripped = False
            try:
                while True:
                    data = u.recv(65536)
                    if not data:
                        break
                    if drip.is_set() and not dripped:
                        dripped = True
                        info["record_bytes"] = len(data)
                        for index, value in enumerate(data):
                            if index:
                                time.sleep(DRIP_MS / 1000)
                            if stop.is_set():
                                return
                            c.sendall(bytes([value]))
                    else:
                        c.sendall(data)
            except OSError:
                pass

        threading.Thread(target=upstream, daemon=True).start()
        threading.Thread(target=downstream, daemon=True).start()

    threading.Thread(target=server, daemon=True).start()
    threading.Thread(target=proxy, daemon=True).start()
    raw = socket.create_connection(prx.getsockname())
    cs = client_ctx.wrap_socket(raw, server_hostname="localhost")
    wait = snippet_select.recv_wait if mode == "deadline" else recv_wait_reset
    try:
        cs.setblocking(False)
        drip.set()
        cs.send(b"H")
        start = time.perf_counter()
        outcome = ""
        returned = 0
        try:
            returned = len(wait(cs, timeout=TIMEOUT))
            outcome = "returned"
        except TimeoutError:
            outcome = "TimeoutError"
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)
        return {
            "case": mode,
            "protocol": cs.version(),
            "payload": PAYLOAD,
            "record_bytes": info.get("record_bytes", 0),
            "drip_ms": DRIP_MS,
            "timeout_s": TIMEOUT,
            "outcome": outcome,
            "bytes_returned": returned,
            "elapsed_ms": elapsed_ms,
            "result": f"{mode}: {outcome} returned={returned} elapsed_ms={elapsed_ms}",
        }
    finally:
        stop.set()
        done.set()
        try:
            cs.close()
        except OSError:
            pass
        srv.close()
        prx.close()


if __name__ == "__main__":
    sys.stdout.write(json.dumps(run(sys.argv[1])) + "\n")
