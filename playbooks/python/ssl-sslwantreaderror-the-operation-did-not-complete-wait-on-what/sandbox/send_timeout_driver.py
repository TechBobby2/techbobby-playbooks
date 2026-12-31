#!/usr/bin/env python3
"""After sslwant.send_all() raises TimeoutError: is the socket safe to reuse?

Phase 1 fills a loopback TLS 1.3 pair's send buffer with 16,384-byte send() calls until
SSLWantWriteError and records the capacity (2,621,440 bytes on this host).

Phase 2 opens a fresh pair, drains the session tickets, sets the client non-blocking and
calls sslwant.send_all(client, b"Q" * (capacity + 16,384), timeout=0.1) while the server
reads nothing. send_all() raises TimeoutError with 16,384 bytes of the payload left
pending inside OpenSSL. The server then drains, and the caller sends a new buffer of
b"R" on the same socket:

    full_length     b"R" * (capacity + 16,384), the length send_all was given
    pending_length  b"R" * 16,384, the length still pending

The driver records what send() returned and how many old (Q) and new (R) bytes reached
the peer after the retry.
"""
from __future__ import annotations

import json
import select
import ssl
import sys
import threading
import time

import sslwant
from tlspair import TlsPair

CHUNK = 16384
TIMEOUT_S = 0.1
CASES = ("full_length", "pending_length")


def idle_want_read(sock) -> None:
    while True:
        try:
            sock.recv(1)
        except ssl.SSLWantReadError:
            if not select.select([sock], [], [], 0)[0]:
                return


def measure_capacity() -> tuple[int, int]:
    pair = TlsPair()
    try:
        cs = pair.cs
        cs.setblocking(False)
        idle_want_read(cs)
        sent = 0
        calls = 0
        try:
            while True:
                sent += cs.send(b"a" * CHUNK)
                calls += 1
        except ssl.SSLWantWriteError:
            pass
        return sent, calls
    finally:
        pair.close()


def drain_into(pair, holder: dict) -> None:
    pair.ss.settimeout(0.4)
    buf = bytearray()
    try:
        while True:
            chunk = pair.ss.recv(65536)
            if not chunk:
                break
            buf.extend(chunk)
    except (TimeoutError, OSError):
        pass
    holder["buf"] = bytes(buf)


def run(case: str) -> dict:
    if case not in CASES:
        raise SystemExit(f"unknown case {case!r}")
    capacity, fill_calls = measure_capacity()
    payload_bytes = capacity + CHUNK
    pair = TlsPair()
    try:
        cs = pair.cs
        cs.setblocking(False)
        idle_want_read(cs)
        start = time.perf_counter()
        raised = None
        message = ""
        try:
            sslwant.send_all(cs, b"Q" * payload_bytes, timeout=TIMEOUT_S)
        except TimeoutError as exc:
            raised = type(exc).__name__
            message = str(exc)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 1)

        before_holder: dict = {}
        first = threading.Thread(target=drain_into, args=(pair, before_holder), daemon=True)
        first.start()
        first.join(3)
        before = before_holder.get("buf", b"")
        pending = payload_bytes - len(before)

        retry_length = payload_bytes if case == "full_length" else pending
        after_holder: dict = {}
        second = threading.Thread(target=drain_into, args=(pair, after_holder), daemon=True)
        second.start()
        retry_return = None
        retry_raised = None
        retry_errno = None
        retry_message = ""
        try:
            retry_return = cs.send(b"R" * retry_length)
        except Exception as exc:                       # noqa: BLE001 - recorded
            retry_raised = type(exc).__name__
            retry_errno = getattr(exc, "errno", None)
            retry_message = str(exc)
        second.join(3)
        after = after_holder.get("buf", b"")
        old_q = after.count(ord("Q"))
        new_r = after.count(ord("R"))
        return {
            "case": case,
            "capacity_bytes": capacity,
            "fill_calls": fill_calls,
            "payload_bytes": payload_bytes,
            "timeout_s": TIMEOUT_S,
            "raised": raised,
            "message": message,
            "elapsed_ms": elapsed_ms,
            "before_retry_bytes": len(before),
            "before_retry_q": before.count(ord("Q")),
            "pending_bytes": pending,
            "retry_length": retry_length,
            "retry_return": retry_return,
            "retry_raised": retry_raised,
            "retry_errno": retry_errno,
            "retry_message": retry_message,
            "after_retry_bytes": len(after),
            "old_q_bytes": old_q,
            "new_r_bytes": new_r,
            "result": (f"{case}: raised={raised} pending={pending} retry="
                       f"{retry_raised or retry_return} old_q={old_q} new_r={new_r}"),
        }
    finally:
        pair.close()


if __name__ == "__main__":
    sys.stdout.write(json.dumps(run(sys.argv[1])) + "\n")
