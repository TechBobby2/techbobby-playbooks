#!/usr/bin/env python3
"""Run one non-blocking or blocking TLS handshake between two threads and print JSON."""
from __future__ import annotations

import json
import select
import socket
import ssl
import sys
import threading
import time

from tlspair import make_contexts

MAX_STEPS = 20


def drive(sock):
    steps = []
    start = time.perf_counter()
    while len(steps) < MAX_STEPS:
        try:
            sock.do_handshake()
            steps.append("done")
            break
        except ssl.SSLWantReadError:
            steps.append("want_read")
            select.select([sock], [], [], 2)
        except ssl.SSLWantWriteError:
            steps.append("want_write")
            select.select([], [sock], [], 2)
    ms = (time.perf_counter() - start) * 1000
    return {
        "steps": steps,
        "want_read": steps.count("want_read"),
        "want_write": steps.count("want_write"),
        "done": steps.count("done"),
        "version": sock.version(),
        "cipher": sock.cipher()[0] if sock.cipher() else None,
        "ms": round(ms, 3),
    }


def nonblocking(case):
    max_version = ssl.TLSVersion.TLSv1_2 if case == "tls12" else None
    server_ctx, client_ctx = make_contexts(max_version)
    a, b = socket.socketpair()
    result = {}

    def serve():
        a.setblocking(False)
        ss = server_ctx.wrap_socket(a, server_side=True, do_handshake_on_connect=False)
        result["server"] = drive(ss)
        time.sleep(0.2)
        ss.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    b.setblocking(False)
    cs = client_ctx.wrap_socket(b, server_hostname="localhost",
                                do_handshake_on_connect=False)
    result["client"] = drive(cs)
    thread.join(5)
    cs.close()
    a.close()
    b.close()
    return result


def blocking(case):
    max_version = ssl.TLSVersion.TLSv1_2 if case == "blocking_tls12" else None
    server_ctx, client_ctx = make_contexts(max_version)
    a, b = socket.socketpair()
    result = {}

    def serve():
        start = time.perf_counter()
        ss = server_ctx.wrap_socket(a, server_side=True)
        ms = (time.perf_counter() - start) * 1000
        result["server"] = {"steps": ["done"], "want_read": 0, "want_write": 0, "done": 1,
                            "version": ss.version(),
                            "cipher": ss.cipher()[0] if ss.cipher() else None,
                            "ms": round(ms, 3)}
        time.sleep(0.2)
        ss.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    start = time.perf_counter()
    cs = client_ctx.wrap_socket(b, server_hostname="localhost")
    ms = (time.perf_counter() - start) * 1000
    result["client"] = {"steps": ["done"], "want_read": 0, "want_write": 0, "done": 1,
                        "version": cs.version(),
                        "cipher": cs.cipher()[0] if cs.cipher() else None,
                        "ms": round(ms, 3)}
    thread.join(5)
    cs.close()
    a.close()
    b.close()
    return result


def main():
    case = sys.argv[1]
    result = blocking(case) if case.startswith("blocking") else nonblocking(case)
    result["case"] = case
    print(json.dumps(result))


if __name__ == "__main__":
    main()
