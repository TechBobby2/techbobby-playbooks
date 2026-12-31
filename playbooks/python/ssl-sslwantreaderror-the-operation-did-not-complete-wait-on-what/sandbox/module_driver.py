#!/usr/bin/env python3
"""Run one sslwant.py check, or the echo stress, in a fresh interpreter and print JSON."""
from __future__ import annotations

import hashlib
import json
import select
import socket
import ssl
import sys
import threading
import time

import sslwant
from tlspair import TlsPair, make_contexts


def result(ok: bool, text: str) -> dict:
    return {"ok": bool(ok), "result": text}


def idle_want_read(sock):
    sock.setblocking(False)
    while True:
        try:
            sock.recv(1)
        except ssl.SSLWantReadError as exc:
            if not select.select([sock], [], [], 0)[0]:
                return exc


def check_classify_want_read():
    exc = ssl.SSLWantReadError(2, "x")
    return result(sslwant.classify(exc) == "want_read", f"classify={sslwant.classify(exc)}")


def check_classify_want_write():
    exc = ssl.SSLWantWriteError(3, "x")
    return result(sslwant.classify(exc) == "want_write", f"classify={sslwant.classify(exc)}")


def check_classify_eof():
    exc = ssl.SSLEOFError(8, "x")
    return result(sslwant.classify(exc) == "eof", f"classify={sslwant.classify(exc)}")


def check_classify_timeout():
    exc = TimeoutError("x")
    return result(sslwant.classify(exc) == "timeout", f"classify={sslwant.classify(exc)}")


def check_classify_ssl_error():
    exc = ssl.SSLError(1, "x")
    return result(sslwant.classify(exc) == "ssl_error", f"classify={sslwant.classify(exc)}")


def check_classify_os_error():
    exc = OSError(5, "x")
    return result(sslwant.classify(exc) == "os_error", f"classify={sslwant.classify(exc)}")


def check_classify_other():
    exc = ValueError("x")
    return result(sslwant.classify(exc) == "other", f"classify={sslwant.classify(exc)}")


def check_is_want_read():
    ok = (sslwant.is_want_read(ssl.SSLWantReadError(2, "x"))
          and not sslwant.is_want_read(ssl.SSLWantWriteError(3, "x")))
    return result(ok, f"read=True write=False ok={ok}")


def check_is_want_write():
    ok = (sslwant.is_want_write(ssl.SSLWantWriteError(3, "x"))
          and not sslwant.is_want_write(ssl.SSLWantReadError(2, "x")))
    return result(ok, f"write=True read=False ok={ok}")


def check_wait_direction_read():
    pair = TlsPair()
    try:
        exc = idle_want_read(pair.cs)
        start = time.perf_counter()
        ready = sslwant.wait_direction(pair.cs, exc, 0.02)
        ms = round((time.perf_counter() - start) * 1000, 1)
        return result(ready is False and 15 <= ms <= 80,
                      f"kind={sslwant.classify(exc)} ready={ready} ms={ms}")
    finally:
        pair.close()


def check_wait_direction_write():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        ready = sslwant.wait_direction(pair.cs, ssl.SSLWantWriteError(3, "x"), 0.05)
        return result(ready is True, f"ready={ready}")
    finally:
        pair.close()


def check_wait_direction_rejects():
    pair = TlsPair()
    try:
        try:
            sslwant.wait_direction(pair.cs, ValueError("x"), 0.01)
            return result(False, "no exception")
        except ValueError as exc:
            return result("not a want-read" in str(exc), f"ValueError={exc}")
    finally:
        pair.close()


def first_byte(sock):
    while True:
        try:
            return sock.recv(1)
        except ssl.SSLWantReadError:
            if not select.select([sock], [], [], 1)[0]:
                raise TimeoutError("no byte")


def check_pending_after_recv1():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"A" * 100)
        pair.cs.setblocking(False)
        first = first_byte(pair.cs)
        pending = sslwant.pending(pair.cs)
        return result(len(first) == 1 and pending == 99, f"first={len(first)} pending={pending}")
    finally:
        pair.close()


def check_readable_with_pending():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"A" * 100)
        pair.cs.setblocking(False)
        first_byte(pair.cs)
        raw_ready = bool(select.select([pair.cs], [], [], 0)[0])
        readable = sslwant.readable(pair.cs)
        start = time.perf_counter()
        rest = sslwant.recv_some(pair.cs, 100)
        ms = round((time.perf_counter() - start) * 1000, 1)
        ok = (not raw_ready) and readable and rest == b"A" * 99 and ms < 50
        return result(ok, f"pending=99 raw_ready={raw_ready} readable={readable} "
                          f"rest={len(rest)} ms={ms}")
    finally:
        pair.close()


def check_wait_for_read_timeout():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        start = time.perf_counter()
        ready = sslwant.wait_for(pair.cs, write=False, timeout=0.02)
        ms = round((time.perf_counter() - start) * 1000, 1)
        return result(ready is False and 15 <= ms <= 80, f"ready={ready} ms={ms}")
    finally:
        pair.close()


def check_wait_for_read_ready():
    pair = TlsPair()

    def sender():
        time.sleep(0.02)
        pair.ss.sendall(b"hi")

    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        threading.Thread(target=sender, daemon=True).start()
        ready = sslwant.wait_for(pair.cs, write=False, timeout=1.0)
        data = sslwant.recv_some(pair.cs, 10, timeout=1.0)
        return result(ready is True and data == b"hi", f"ready={ready} data={data!r}")
    finally:
        pair.close()


def check_handshake_completes():
    server_ctx, client_ctx = make_contexts()
    a, b = socket.socketpair()
    holder = {}

    def serve():
        ss = server_ctx.wrap_socket(a, server_side=True)
        holder["version"] = ss.version()
        time.sleep(0.3)
        ss.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    cs = client_ctx.wrap_socket(b, server_hostname="localhost", do_handshake_on_connect=False)
    cs.setblocking(False)
    sslwant.handshake(cs, timeout=2.0)
    for _ in range(100):
        if "version" in holder:
            break
        time.sleep(0.005)
    ok = cs.version() == "TLSv1.3" and holder.get("version") == "TLSv1.3"
    return result(ok, f"client={cs.version()} server={holder.get('version')}")


def check_wrap_nonblocking():
    server_ctx, client_ctx = make_contexts()
    a, b = socket.socketpair()

    def serve():
        ss = server_ctx.wrap_socket(a, server_side=True)
        time.sleep(0.2)
        ss.close()

    threading.Thread(target=serve, daemon=True).start()
    cs = sslwant.wrap_nonblocking(b, client_ctx, server_hostname="localhost", timeout=2.0)
    ok = isinstance(cs, ssl.SSLSocket) and cs.getblocking() is False and cs.version() == "TLSv1.3"
    return result(ok, f"type={type(cs).__name__} blocking={cs.getblocking()} version={cs.version()}")


def check_handshake_timeout():
    _, client_ctx = make_contexts()
    a, b = socket.socketpair()
    cs = client_ctx.wrap_socket(b, server_hostname="localhost", do_handshake_on_connect=False)
    cs.setblocking(False)
    start = time.perf_counter()
    try:
        sslwant.handshake(cs, timeout=0.05)
        return result(False, "no exception")
    except TimeoutError as exc:
        ms = round((time.perf_counter() - start) * 1000, 1)
        return result(40 <= ms <= 200, f"TimeoutError={exc} ms={ms}")
    finally:
        a.close()
        b.close()


def check_unwrap_retries():
    pair = TlsPair()

    def server():
        time.sleep(0.05)
        pair.ss.unwrap()

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=server, daemon=True).start()
        raw = sslwant.unwrap(pair.cs, timeout=2.0)
        plain = getattr(raw, "_sslobj", "missing") is None
        ok = type(raw).__name__ == "SSLSocket" and plain
        return result(ok, f"type={type(raw).__name__} plain={plain}")
    finally:
        pair.close()


def check_recv_exact_zero_timeout():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"z" * 10)
        pair.cs.setblocking(False)
        first = first_byte(pair.cs)
        data = sslwant.recv_exact(pair.cs, 9, timeout=0.0)
        ok = first == b"z" and data == b"z" * 9
        return result(ok, f"len={len(data)} equal={ok}")
    finally:
        pair.close()


def check_recv_some_timeout():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        start = time.perf_counter()
        try:
            sslwant.recv_some(pair.cs, 10, timeout=0.05)
            return result(False, "no exception")
        except TimeoutError as exc:
            ms = round((time.perf_counter() - start) * 1000, 1)
            return result(40 <= ms <= 200, f"TimeoutError={exc} ms={ms}")
    finally:
        pair.close()


def check_recv_exact_reads_n():
    pair = TlsPair()
    payload = b"0123456789" * 30

    def sender():
        for index in range(0, len(payload), 100):
            time.sleep(0.005)
            pair.ss.sendall(payload[index:index + 100])

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=sender, daemon=True).start()
        data = sslwant.recv_exact(pair.cs, len(payload), timeout=2.0)
        return result(data == payload, f"len={len(data)} equal={data == payload}")
    finally:
        pair.close()


def check_recv_exact_eof():
    pair = TlsPair()

    def sender():
        pair.ss.sendall(b"x" * 50)
        time.sleep(0.05)
        pair.ss.close()

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=sender, daemon=True).start()
        try:
            sslwant.recv_exact(pair.cs, 100, timeout=1.0)
            return result(False, "no exception")
        except EOFError as exc:
            return result("closed after 50 of 100 bytes" in str(exc), f"EOFError={exc}")
    finally:
        pair.close()


def check_send_all_large():
    pair = TlsPair()
    payload = (b"0123456789abcdef" * 65536)
    received = {}

    def echo():
        pair.ss.settimeout(5)
        total = 0
        digest = hashlib.sha256()
        while total < len(payload):
            chunk = pair.ss.recv(65536)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
            pair.ss.sendall(chunk)
        received["bytes"] = total
        received["sha"] = digest.hexdigest()

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=echo, daemon=True).start()
        start = time.perf_counter()
        sent = sslwant.send_all(pair.cs, payload, timeout=10.0)
        back = sslwant.recv_exact(pair.cs, len(payload), timeout=10.0)
        ms = round((time.perf_counter() - start) * 1000, 1)
        ok = (sent == len(payload) and back == payload
              and received.get("sha") == hashlib.sha256(payload).hexdigest())
        return result(ok, f"sent={sent} back={len(back)} equal={back == payload} ms={ms}")
    finally:
        pair.close()


def check_send_all_timeout():
    pair = TlsPair()
    payload = b"x" * (4 * 1024 * 1024)
    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        start = time.perf_counter()
        try:
            sslwant.send_all(pair.cs, payload, timeout=0.1)
            return result(False, "no exception")
        except TimeoutError as exc:
            ms = round((time.perf_counter() - start) * 1000, 1)
            return result(80 <= ms <= 400, f"TimeoutError={exc} ms={ms}")
    finally:
        pair.close()


def stress():
    pair = TlsPair()
    size = 512
    trips = 200
    payload = bytes(range(256)) * 2
    echoed = {}

    def echo():
        pair.ss.settimeout(10)
        total = 0
        while total < size * trips:
            try:
                chunk = pair.ss.recv(65536)
            except (TimeoutError, OSError):
                break
            if not chunk:
                break
            total += len(chunk)
            pair.ss.sendall(chunk)
        echoed["bytes"] = total

    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        worker = threading.Thread(target=echo, daemon=True)
        worker.start()
        errors = 0
        start = time.perf_counter()
        for _ in range(trips):
            try:
                sslwant.send_all(pair.cs, payload, timeout=5.0)
                back = sslwant.recv_exact(pair.cs, size, timeout=5.0)
                if back != payload:
                    errors += 1
            except Exception:  # noqa: BLE001 - counted
                errors += 1
        ms = round((time.perf_counter() - start) * 1000, 1)
        worker.join(5)
        return {"trips": trips, "size": size, "bytes": size * trips, "errors": errors,
                "ms": ms, "echoed": echoed.get("bytes", 0)}
    finally:
        pair.close()


CHECKS = {name[len("check_"):]: func for name, func in list(globals().items())
          if name.startswith("check_")}


def main():
    name = sys.argv[1]
    if name == "stress":
        print(json.dumps(stress()))
        return
    print(json.dumps(CHECKS[name]()))


if __name__ == "__main__":
    main()
