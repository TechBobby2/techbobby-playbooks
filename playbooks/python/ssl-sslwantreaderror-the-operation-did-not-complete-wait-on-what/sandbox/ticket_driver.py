#!/usr/bin/env python3
"""No application data sent after the handshake: does select() say readable?

TLS 1.3 sends NewSessionTicket messages after the handshake finishes. With the default
num_tickets (2) the client's socket becomes readable with no application data behind it,
and recv() raises SSLWantReadError instead of returning bytes. TLS 1.3 with the server's
num_tickets set to 0 and TLS 1.2 are the controls.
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


def make_contexts(max_version=None, server_num_tickets=None):
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(CERT, KEY)
    if server_num_tickets is not None:
        server.num_tickets = server_num_tickets
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.check_hostname = False
    client.verify_mode = ssl.CERT_NONE
    if max_version is not None:
        server.maximum_version = max_version
        client.maximum_version = max_version
    return server, client


def run(case: str) -> dict:
    max_version = ssl.TLSVersion.TLSv1_2 if case == "tls12" else None
    server_tickets = 0 if case == "tls13_no_tickets" else None
    server_ctx, client_ctx = make_contexts(max_version, server_tickets)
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
        readable_now = bool(select.select([cs], [], [], 0)[0])
        events: list[str] = []
        errnos: list[int] = []
        messages: list[str] = []
        idle_wait_ms = 0.0
        for _ in range(8):
            start = time.perf_counter()
            if not select.select([cs], [], [], 0.15)[0]:
                idle_wait_ms = round((time.perf_counter() - start) * 1000, 1)
                break
            try:
                chunk = cs.recv(64)
                events.append("eof" if not chunk else f"data:{len(chunk)}")
            except ssl.SSLWantReadError as exc:
                events.append("want_read")
                errnos.append(exc.errno)
                messages.append(str(exc))
        # A direct recv() after the loop: the socket is idle, so it must want to read.
        try:
            cs.recv(64)
            direct = "data"
        except ssl.SSLWantReadError:
            direct = "SSLWantReadError"
        # Control: the server now sends two bytes; the same client must receive them.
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
            "version": cs.version(),
            "server_num_tickets": server_ctx.num_tickets,
            "readable_now": readable_now,
            "events": events,
            "ticket_events": ticket_events,
            "ticket_errnos": sorted(set(errnos)),
            "ticket_message": messages[0] if messages else "",
            "idle_wait_ms": idle_wait_ms,
            "direct_recv": direct,
            "app_data": app.decode("ascii", "replace"),
            "app_data_ok": app == b"hi",
            "result": (f"{cs.version()} tickets={server_ctx.num_tickets} "
                       f"readable_now={readable_now} ticket_events={ticket_events} "
                       f"direct={direct} app={app.decode('ascii', 'replace')}"),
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
