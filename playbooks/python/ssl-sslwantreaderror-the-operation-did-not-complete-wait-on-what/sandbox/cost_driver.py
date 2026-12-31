#!/usr/bin/env python3
"""Time one wait method on an idle non-blocking TLS socket; print JSON."""
from __future__ import annotations

import json
import select
import selectors
import ssl
import sys
import time

from tlspair import TlsPair

CALLS = {
    "want_read": 100000,
    "select_select": 20000,
    "SelectSelector": 20000,
    "PollSelector": 20000,
    "EpollSelector": 20000,
}


def consume_tickets(sock):
    while True:
        try:
            sock.recv(1)
        except ssl.SSLWantReadError:
            if not select.select([sock], [], [], 0)[0]:
                return


def main():
    method = sys.argv[1]
    calls = CALLS[method]
    pair = TlsPair()
    try:
        sock = pair.cs
        sock.setblocking(False)
        consume_tickets(sock)
        exceptions = 0
        if method == "want_read":
            start = time.perf_counter()
            for _ in range(calls):
                try:
                    sock.recv(1)
                except ssl.SSLWantReadError:
                    exceptions += 1
            ms = (time.perf_counter() - start) * 1000
        elif method == "select_select":
            start = time.perf_counter()
            for _ in range(calls):
                select.select([sock], [], [], 0)
            ms = (time.perf_counter() - start) * 1000
        else:
            selector = getattr(selectors, method)()
            selector.register(sock, selectors.EVENT_READ)
            start = time.perf_counter()
            for _ in range(calls):
                selector.select(0)
            ms = (time.perf_counter() - start) * 1000
            selector.close()
        print(json.dumps({"method": method, "calls": calls, "exceptions": exceptions,
                          "ms": round(ms, 3)}))
    finally:
        pair.close()


if __name__ == "__main__":
    main()
