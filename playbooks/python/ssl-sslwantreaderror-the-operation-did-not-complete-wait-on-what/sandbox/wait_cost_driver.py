#!/usr/bin/env python3
"""Hold one 500 ms wait on an idle non-blocking TLS 1.3 socket and report CPU time.

Three ways to wait the same 500 ms for no data:
    busy_recv       call recv() in a loop and catch SSLWantReadError until the deadline
    select_select   one select.select([sock], [], [], 0.5) call
    PollSelector    one selectors.PollSelector().select(0.5) call

The TLS 1.3 session tickets are drained first (a readable socket with no ticket left
after 100 ms of silence), so the socket really is idle during the timed wait.
"""
from __future__ import annotations

import json
import select
import selectors
import ssl
import sys
import time

from tlspair import TlsPair

WAIT_S = 0.5


def drain_tickets(sock) -> int:
    popped = 0
    while True:
        if not select.select([sock], [], [], 0.1)[0]:
            return popped
        try:
            sock.recv(1)
        except ssl.SSLWantReadError:
            popped += 1


def main() -> None:
    method = sys.argv[1]
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else WAIT_S
    pair = TlsPair()
    try:
        sock = pair.cs
        sock.setblocking(False)
        tickets = drain_tickets(sock)
        calls = 0
        exceptions = 0
        readable = False
        if method == "busy_recv":
            cpu0 = time.process_time()
            wall0 = time.perf_counter()
            deadline = wall0 + wait
            while time.perf_counter() < deadline:
                try:
                    sock.recv(1)
                except ssl.SSLWantReadError:
                    exceptions += 1
                calls += 1
            wall = time.perf_counter() - wall0
            cpu = time.process_time() - cpu0
        elif method == "select_select":
            cpu0 = time.process_time()
            wall0 = time.perf_counter()
            readable = bool(select.select([sock], [], [], wait)[0])
            wall = time.perf_counter() - wall0
            cpu = time.process_time() - cpu0
            calls = 1
        elif method in ("PollSelector", "EpollSelector", "SelectSelector"):
            selector = getattr(selectors, method)()
            selector.register(sock, selectors.EVENT_READ)
            try:
                cpu0 = time.process_time()
                wall0 = time.perf_counter()
                readable = bool(selector.select(wait))
                wall = time.perf_counter() - wall0
                cpu = time.process_time() - cpu0
            finally:
                selector.close()
            calls = 1
        else:
            raise SystemExit(f"unknown method {method}")
        print(json.dumps({
            "method": method, "wait_ms_requested": round(wait * 1000, 1),
            "wall_ms": round(wall * 1000, 3), "cpu_ms": round(cpu * 1000, 3),
            "calls": calls, "exceptions": exceptions, "readable": readable,
            "tickets_drained": tickets,
        }))
    finally:
        pair.close()


if __name__ == "__main__":
    main()
