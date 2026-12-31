#!/usr/bin/env python3
"""After SSLWantWriteError: what does a retry send() do with a different buffer?

The send buffer is filled with 16,384-byte chunks of b"a" until send() raises
SSLWantWriteError. The retry then calls send() once with one of four buffers:

    short_buffer     1,000 bytes (a different length)
    same_length_new  16,384 bytes of b"B" (the same length, different content)
    longer_buffer    24,576 bytes: b"B" * 16384 + b"C" * 8192
    same_exact       the same 16,384 bytes of b"a" again

The server drains concurrently; the stream it received is then split at the fill byte
count so the bytes the retry put on the wire can be counted.
"""
from __future__ import annotations

import json
import select
import ssl
import sys
import threading

from tlspair import TlsPair

OLD = b"a" * 16384
CASES = {
    "short_buffer": b"z" * 1000,
    "same_length_new": b"B" * 16384,
    "longer_buffer": b"B" * 16384 + b"C" * 8192,
    "same_exact": OLD,
}


def run(case: str) -> dict:
    newbuf = CASES[case]
    pair = TlsPair()
    try:
        cs = pair.cs
        cs.setblocking(False)
        sent = 0
        calls = 0
        fill_exc = None
        try:
            while True:
                sent += cs.send(OLD)
                calls += 1
        except ssl.SSLWantWriteError as exc:
            fill_exc = exc
        holder: dict = {}

        def drain() -> None:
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

        thread = threading.Thread(target=drain, daemon=True)
        thread.start()
        writable = bool(select.select([], [cs], [], 0.25)[1])
        retry_return = None
        retry_raised = None
        retry_errno = None
        retry_message = ""
        try:
            retry_return = cs.send(newbuf)
        except Exception as exc:                       # noqa: BLE001 - recorded
            retry_raised = type(exc).__name__
            retry_errno = getattr(exc, "errno", None)
            retry_message = str(exc)
        thread.join(2)
        data = holder.get("buf", b"")
        tail = data[sent:]
        tail_old = tail.count(ord("a"))
        return {
            "case": case,
            "fill_bytes": sent,
            "fill_calls": calls,
            "fill_exception": type(fill_exc).__name__,
            "fill_errno": fill_exc.errno,
            "fill_message": str(fill_exc),
            "writable": writable,
            "retry_length": len(newbuf),
            "retry_return": retry_return,
            "retry_raised": retry_raised,
            "retry_errno": retry_errno,
            "retry_message": retry_message,
            "stream_total": len(data),
            "tail_bytes": len(tail),
            "tail_old_bytes": tail_old,
            "tail_new_bytes": len(tail) - tail_old,
            "new_head_on_wire": tail.count(ord("B")),
            "new_tail_on_wire": tail.count(ord("C")),
            "result": (f"{case}: retry={retry_raised or retry_return} "
                       f"tail={len(tail)} old={tail_old} new={len(tail) - tail_old}"),
        }
    finally:
        pair.close()


if __name__ == "__main__":
    sys.stdout.write(json.dumps(run(sys.argv[1])) + "\n")
