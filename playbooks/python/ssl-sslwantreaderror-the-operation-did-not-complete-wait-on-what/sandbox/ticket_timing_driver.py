#!/usr/bin/env python3
"""When does the loop look? The TLS 1.3 session-ticket count depends on it.

A TLS 1.3 loopback pair with the default num_tickets (2) sends nothing after the
handshake. The client starts its select()/recv() loop either right after the handshake
(delay_ms 0) or 50 ms later, and counts how many times select() reports readable and
recv() raises SSLWantReadError before the socket goes quiet.
"""
from __future__ import annotations

import json
import select
import socket
import ssl
import sys
import threading
import time

from tlspair import CERT, KEY

DELAYS = {"immediate": 0, "after_50ms": 50}


def run(case: str) -> dict:
    delay_ms = DELAYS[case]
    server_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_ctx.load_cert_chain(CERT, KEY)
    client_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client_ctx.check_hostname = False
    client_ctx.verify_mode = ssl.CERT_NONE
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(4)
    ready = threading.Event()
    stop = threading.Event()
    holder: dict = {}

    def serve() -> None:
        try:
            conn, _ = listener.accept()
            holder["ss"] = server_ctx.wrap_socket(conn, server_side=True)
            ready.set()
            stop.wait(15)
        except Exception as exc:                       # noqa: BLE001 - carried to main
            holder["error"] = exc
            ready.set()

    threading.Thread(target=serve, daemon=True).start()
    raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    raw.connect(listener.getsockname())
    cs = client_ctx.wrap_socket(raw, server_hostname="localhost")
    if not ready.wait(5) or "error" in holder:
        raise SystemExit(f"handshake failed: {holder.get('error')}")
    try:
        cs.setblocking(False)
        if delay_ms:
            time.sleep(delay_ms / 1000)
        readable_now = bool(select.select([cs], [], [], 0)[0])
        events: list[str] = []
        idle_wait_ms = 0.0
        for _ in range(8):
            start = time.perf_counter()
            if not select.select([cs], [], [], 0.15)[0]:
                idle_wait_ms = round((time.perf_counter() - start) * 1000, 1)
                break
            try:
                chunk = cs.recv(64)
                events.append("eof" if not chunk else f"data:{len(chunk)}")
            except ssl.SSLWantReadError:
                events.append("want_read")
        try:
            cs.recv(64)
            direct = "data"
        except ssl.SSLWantReadError:
            direct = "SSLWantReadError"
        holder["ss"].sendall(b"hi")
        app = b""
        deadline = time.perf_counter() + 1.0
        while time.perf_counter() < deadline and not app:
            if select.select([cs], [], [], 0.2)[0]:
                try:
                    app = cs.recv(64)
                except ssl.SSLWantReadError:
                    pass
        ticket_events = events.count("want_read")
        return {
            "case": case,
            "delay_ms": delay_ms,
            "version": cs.version(),
            "server_num_tickets": server_ctx.num_tickets,
            "readable_now": readable_now,
            "events": events,
            "ticket_events": ticket_events,
            "idle_wait_ms": idle_wait_ms,
            "direct_recv": direct,
            "app_data": app.decode("ascii", "replace"),
            "app_data_ok": app == b"hi",
            "result": (f"{case}: delay_ms={delay_ms} readable_now={readable_now} "
                       f"ticket_events={ticket_events} direct={direct} "
                       f"app={app.decode('ascii', 'replace')}"),
        }
    finally:
        stop.set()
        try:
            cs.close()
        except OSError:
            pass
        listener.close()


if __name__ == "__main__":
    sys.stdout.write(json.dumps(run(sys.argv[1])) + "\n")
