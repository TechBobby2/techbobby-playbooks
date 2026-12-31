#!/usr/bin/env python3
"""Run one read/write scenario on a loopback TLS pair and print the outcome as JSON."""
from __future__ import annotations

import json
import select
import socket
import ssl
import sys
import threading
import time

from tlspair import TlsPair


def describe(exc: BaseException) -> dict:
    return {
        "raised": type(exc).__name__,
        "errno": getattr(exc, "errno", None),
        "message": str(exc),
        "is_ssl_error": isinstance(exc, ssl.SSLError),
        "is_blocking_io": isinstance(exc, BlockingIOError),
    }


def recv_no_data():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        try:
            pair.cs.recv(64)
            return {"raised": None, "returned": "no exception"}
        except Exception as exc:  # noqa: BLE001 - recorded
            return describe(exc)
    finally:
        pair.close()


def recv_timeout_zero():
    pair = TlsPair()
    try:
        pair.cs.settimeout(0.0)
        try:
            pair.cs.recv(64)
            return {"raised": None, "returned": "no exception"}
        except Exception as exc:  # noqa: BLE001
            return describe(exc)
    finally:
        pair.close()


def recv_timeout_50ms():
    pair = TlsPair()
    try:
        pair.cs.settimeout(0.05)
        start = time.perf_counter()
        try:
            pair.cs.recv(64)
            return {"raised": None, "returned": "no exception"}
        except Exception as exc:  # noqa: BLE001
            row = describe(exc)
            row["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 1)
            return row
    finally:
        pair.close()


def send_fill():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        chunk = b"x" * 16384
        sent = 0
        calls = 0
        try:
            while calls < 100000:
                sent += pair.cs.send(chunk)
                calls += 1
            return {"raised": None, "returned": "no exception"}
        except Exception as exc:  # noqa: BLE001
            row = describe(exc)
            row["bytes_sent"] = sent
            row["calls"] = calls
            row["sndbuf"] = pair.cs.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
            return row
    finally:
        pair.close()


def recv_close_notify():
    pair = TlsPair()
    holder = {}

    def server():
        try:
            pair.ss.sendall(b"hi")
            holder["unwrap"] = pair.ss.unwrap()
        except Exception as exc:  # noqa: BLE001
            holder["error"] = repr(exc)

    thread = threading.Thread(target=server, daemon=True)
    thread.start()
    try:
        first = pair.cs.recv(16)
        after = pair.cs.recv(16)
        second = pair.cs.recv(16)
        pair.cs.unwrap()
        thread.join(1)
        return {"first": first.decode(), "after_close_notify": after.decode(),
                "second": second.decode(), "eof": after == b"", "server_error": holder.get("error")}
    finally:
        pair.close()


def recv_abrupt_eof():
    pair = TlsPair()
    try:
        pair.ss.shutdown(socket.SHUT_RDWR)
        time.sleep(0.05)
        pair.cs.settimeout(1)
        try:
            data = pair.cs.recv(16)
            return {"raised": None, "returned_bytes": len(data), "eof": data == b""}
        except Exception as exc:  # noqa: BLE001
            return describe(exc)
    finally:
        pair.close()


def recv_abrupt_eof_strict():
    pair = TlsPair(client_kwargs={"suppress_ragged_eofs": False})
    try:
        pair.ss.shutdown(socket.SHUT_RDWR)
        time.sleep(0.05)
        pair.cs.settimeout(1)
        try:
            data = pair.cs.recv(16)
            return {"raised": None, "returned_bytes": len(data)}
        except Exception as exc:  # noqa: BLE001
            return describe(exc)
    finally:
        pair.close()


def unwrap_no_close_notify():
    pair = TlsPair()
    holder = {}

    def server():
        time.sleep(0.05)
        try:
            holder["raw"] = type(pair.ss.unwrap()).__name__
        except Exception as exc:  # noqa: BLE001
            holder["error"] = repr(exc)

    try:
        pair.cs.setblocking(False)
        try:
            pair.cs.unwrap()
            first = {"raised": None}
        except Exception as exc:  # noqa: BLE001
            first = describe(exc)
        thread = threading.Thread(target=server, daemon=True)
        thread.start()
        select.select([pair.cs], [], [], 1)
        try:
            raw = pair.cs.unwrap()
            after = {"returned": type(raw).__name__}
        except Exception as exc:  # noqa: BLE001
            after = describe(exc)
        thread.join(1)
        return {"first": first, "after_close_notify": after, "server": holder.get("raw", holder.get("error"))}
    finally:
        pair.close()


SCENARIOS = {
    "recv_no_data": recv_no_data,
    "recv_timeout_zero": recv_timeout_zero,
    "recv_timeout_50ms": recv_timeout_50ms,
    "send_fill": send_fill,
    "recv_close_notify": recv_close_notify,
    "recv_abrupt_eof": recv_abrupt_eof,
    "recv_abrupt_eof_strict": recv_abrupt_eof_strict,
    "unwrap_no_close_notify": unwrap_no_close_notify,
}


def main():
    print(json.dumps(SCENARIOS[sys.argv[1]]()))


if __name__ == "__main__":
    main()
