#!/usr/bin/env python3
"""Run one pending-buffer or wrong-direction scenario on a loopback TLS pair."""
from __future__ import annotations

import json
import select
import ssl
import sys
import threading
import time

from tlspair import TlsPair


def wait_first_byte(sock):
    while True:
        try:
            return sock.recv(1)
        except ssl.SSLWantReadError:
            if not select.select([sock], [], [], 1)[0]:
                raise TimeoutError("no byte")


def rec_case(payload: int, records: int):
    pair = TlsPair()
    try:
        for index in range(records):
            pair.ss.sendall(bytes([65 + index]) * payload)
        pair.cs.setblocking(False)
        first = wait_first_byte(pair.cs)
        pending = pair.cs.pending()
        ready_now = bool(select.select([pair.cs], [], [], 0)[0])
        start = time.perf_counter()
        waited = select.select([pair.cs], [], [], 0.05)
        wait_ms = round((time.perf_counter() - start) * 1000, 1)
        next_sizes = []
        for _ in range(8):
            try:
                chunk = pair.cs.recv(65536)
            except ssl.SSLWantReadError:
                break
            if not chunk:
                break
            next_sizes.append(len(chunk))
        rest = sum(next_sizes)
        pending_after = pair.cs.pending()
        ready_after = bool(select.select([pair.cs], [], [], 0)[0])
        return {
            "case": f"rec_{payload}" if records == 1 else f"rec_{payload}x{records}",
            "payload": payload, "records": records, "sent_bytes": payload * records,
            "first_len": len(first), "pending_after_first": pending,
            "select_ready_now": ready_now, "select_ready_after_wait": bool(waited[0]),
            "select_wait_ms": wait_ms, "next_recv_sizes": next_sizes,
            "next_recv_calls": len(next_sizes),
            "next_first": next_sizes[0] if next_sizes else 0,
            "next_second": next_sizes[1] if len(next_sizes) > 1 else 0,
            "rest_bytes": rest, "total_received": len(first) + rest,
            "pending_after_rest": pending_after, "select_ready_after_rest": ready_after,
        }
    finally:
        pair.close()


def wrong_wait():
    # TLS 1.2: no post-handshake session tickets, so a readable socket always means
    # application data is waiting.
    pair = TlsPair(max_version=ssl.TLSVersion.TLSv1_2)
    holder = {}

    def drainer():
        time.sleep(0.05)
        pair.ss.settimeout(0.3)
        total = 0
        while True:
            try:
                data = pair.ss.recv(65536)
            except (TimeoutError, OSError):
                break
            if not data:
                break
            total += len(data)
        holder["drained"] = total

    try:
        pair.cs.setblocking(False)
        # Consume the server's post-handshake session tickets first, so a read wait on
        # this socket is waiting for application data and nothing else.
        while True:
            try:
                pair.cs.recv(1)
            except ssl.SSLWantReadError:
                if not select.select([pair.cs], [], [], 0)[0]:
                    break
        chunk = b"x" * 16384
        sent = 0
        calls = 0
        try:
            while calls < 100000:
                sent += pair.cs.send(chunk)
                calls += 1
        except ssl.SSLWantWriteError as exc:
            message = str(exc)
            errno = exc.errno
        read_ready_now = bool(select.select([pair.cs], [], [], 0)[0])
        thread = threading.Thread(target=drainer, daemon=True)
        thread.start()
        start = time.perf_counter()
        read_ready = select.select([pair.cs], [], [], 0.25)[0]
        read_wait_ms = round((time.perf_counter() - start) * 1000, 1)
        write_ready = select.select([], [pair.cs], [], 0.05)[1]
        resumed = pair.cs.send(chunk)
        thread.join(2)
        return {
            "case": "wrong_wait", "fill_bytes": sent, "fill_calls": calls,
            "want_write_errno": errno, "want_write_message": message,
            "read_ready_now": read_ready_now, "read_ready": bool(read_ready),
            "read_wait_ms": read_wait_ms, "write_ready": bool(write_ready),
            "resumed_bytes": resumed, "drained_bytes": holder.get("drained", 0),
        }
    finally:
        pair.close()


def main():
    case = sys.argv[1]
    if case == "wrong_wait":
        result = wrong_wait()
    elif case.endswith("x2"):
        result = rec_case(int(case[4:-2]), 2)
    else:
        result = rec_case(int(case[4:]), 1)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
