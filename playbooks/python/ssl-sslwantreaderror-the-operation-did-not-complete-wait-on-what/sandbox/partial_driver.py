#!/usr/bin/env python3
"""Hold back all but the first bytes of one TLS record and see what select() and recv() say."""
from __future__ import annotations

import json
import select
import socket
import ssl
import sys
import threading
import time

from tlspair import make_contexts

HELD = 5
PAYLOAD = 100


def run() -> dict:
    server_ctx, client_ctx = make_contexts(ssl.TLSVersion.TLSv1_2)
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    prx = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    prx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    prx.bind(("127.0.0.1", 0))
    prx.listen(1)
    hold = threading.Event()
    partial_sent = threading.Event()
    release = threading.Event()
    info: dict = {}

    def server() -> None:
        conn, _ = srv.accept()
        ss = server_ctx.wrap_socket(conn, server_side=True)
        ss.recv(16)
        ss.sendall(b"A" * PAYLOAD)
        release.wait(5)
        time.sleep(0.05)
        ss.close()

    def proxy() -> None:
        c, _ = prx.accept()
        u = socket.create_connection(srv.getsockname())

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
            held = False
            try:
                while True:
                    data = u.recv(65536)
                    if not data:
                        break
                    if hold.is_set() and not held:
                        held = True
                        info["record_bytes"] = len(data)
                        info["header"] = [data[0], data[1], data[2], int.from_bytes(data[3:5], "big")]
                        c.sendall(data[:HELD])
                        partial_sent.set()
                        release.wait(5)
                        c.sendall(data[HELD:])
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
    cs.setblocking(False)
    try:
        hold.set()
        cs.send(b"H")
        if not partial_sent.wait(5):
            raise TimeoutError("the proxy never delivered the first bytes")
        select_ready = bool(select.select([cs], [], [], 1.0)[0])
        try:
            cs.recv(65536)
            first = "data"
        except ssl.SSLWantReadError:
            first = "SSLWantReadError"
        release.set()
        after_bytes = 0
        if select.select([cs], [], [], 2.0)[0]:
            try:
                after_bytes = len(cs.recv(65536))
            except ssl.SSLWantReadError:
                after_bytes = 0
        record_bytes = info.get("record_bytes", 0)
        return {
            "case": "partial_record",
            "protocol": cs.version(),
            "payload": PAYLOAD,
            "record_bytes": record_bytes,
            "header_bytes": info["header"][3],
            "held_bytes": HELD,
            "rest_bytes": record_bytes - HELD,
            "select_ready": select_ready,
            "first": first,
            "after_bytes": after_bytes,
            "result": f"ready={select_ready} held={HELD} of {record_bytes} first={first} "
                      f"after={after_bytes}",
        }
    finally:
        release.set()
        try:
            cs.close()
        except OSError:
            pass
        srv.close()
        prx.close()


if __name__ == "__main__":
    sys.stdout.write(json.dumps(run()) + "\n")
