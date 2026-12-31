#!/usr/bin/env python3
"""Run one edge case of the SSLWantReadError family in a fresh interpreter; print JSON."""
from __future__ import annotations

import select
import socket
import ssl
import sys
import threading
import time

from tlspair import TlsPair, make_contexts


def idle_want_read(sock):
    sock.setblocking(False)
    while True:
        try:
            sock.recv(1)
        except ssl.SSLWantReadError as exc:
            if not select.select([sock], [], [], 0)[0]:
                return exc


def fill_want_write(sock, chunk=b"x" * 16384):
    sock.setblocking(False)
    sent = 0
    try:
        while True:
            sent += sock.send(chunk)
    except ssl.SSLWantWriteError as exc:
        return exc, sent


def case_hierarchy():
    read_cls, write_cls = ssl.SSLWantReadError, ssl.SSLWantWriteError
    text = (f"read_SSLError={issubclass(read_cls, ssl.SSLError)} "
            f"read_OSError={issubclass(read_cls, OSError)} "
            f"read_BlockingIOError={issubclass(read_cls, BlockingIOError)} "
            f"write_SSLError={issubclass(write_cls, ssl.SSLError)}")
    return {"result": text}


def case_errno_codes():
    pair = TlsPair()
    try:
        read_exc = idle_want_read(pair.cs)
        write_exc, _ = fill_want_write(pair.cs)
        return {"result": f"read_errno={read_exc.errno} write_errno={write_exc.errno}"}
    finally:
        pair.close()


def case_handshake_message():
    _, client_ctx = make_contexts()
    a, b = socket.socketpair()
    cs = client_ctx.wrap_socket(b, server_hostname="localhost", do_handshake_on_connect=False)
    cs.setblocking(False)
    try:
        cs.do_handshake()
        return {"result": "no exception"}
    except ssl.SSLWantReadError as exc:
        return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        a.close()
        b.close()


def case_recv_message():
    pair = TlsPair()
    try:
        exc = idle_want_read(pair.cs)
        return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        pair.close()


def case_send_message():
    pair = TlsPair()
    try:
        exc, _ = fill_want_write(pair.cs)
        return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        pair.close()


def case_unwrap_message():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        try:
            pair.cs.unwrap()
            return {"result": "no exception"}
        except ssl.SSLWantReadError as exc:
            return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        pair.close()


def case_wrap_true_nonblocking():
    _, client_ctx = make_contexts()
    a, b = socket.socketpair()
    b.setblocking(False)
    try:
        client_ctx.wrap_socket(b, server_hostname="localhost", do_handshake_on_connect=True)
        return {"result": "no exception"}
    except Exception as exc:  # noqa: BLE001
        return {"result": f"{type(exc).__name__}: {exc}"}
    finally:
        a.close()
        b.close()


def case_caught_as_ssl_error():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        try:
            pair.cs.recv(1)
            return {"result": "no exception"}
        except ssl.SSLError as exc:
            return {"result": f"caught_as=SSLError type={type(exc).__name__}"}
    finally:
        pair.close()


def case_not_blocking_io():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        try:
            pair.cs.recv(1)
            return {"result": "no exception"}
        except BlockingIOError:
            return {"result": "caught_as=BlockingIOError"}
        except ssl.SSLError as exc:
            return {"result": f"BlockingIOError=False SSLError=True type={type(exc).__name__}"}
    finally:
        pair.close()


def case_timeout_zero_wantread():
    pair = TlsPair()
    try:
        pair.cs.settimeout(0.0)
        try:
            pair.cs.recv(1)
            return {"result": "no exception"}
        except Exception as exc:  # noqa: BLE001
            return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        pair.close()


def case_timeout_50ms_timeout():
    pair = TlsPair()
    try:
        pair.cs.settimeout(0.05)
        start = time.perf_counter()
        try:
            pair.cs.recv(1)
            return {"result": "no exception"}
        except Exception as exc:  # noqa: BLE001
            ms = round((time.perf_counter() - start) * 1000, 1)
            return {"result": f"{type(exc).__name__}: {exc}", "elapsed_ms": ms}
    finally:
        pair.close()


def case_write_timeout_50ms():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        chunk = b"x" * 16384
        while True:
            try:
                pair.cs.send(chunk)
            except ssl.SSLWantWriteError:
                break
        pair.cs.settimeout(0.05)
        start = time.perf_counter()
        try:
            pair.cs.send(chunk)
            return {"result": "no exception"}
        except Exception as exc:  # noqa: BLE001
            ms = round((time.perf_counter() - start) * 1000, 1)
            return {"result": f"{type(exc).__name__}: {exc}", "elapsed_ms": ms}
    finally:
        pair.close()


def case_handshake_timeout_50ms():
    _, client_ctx = make_contexts()
    a, b = socket.socketpair()
    cs = client_ctx.wrap_socket(b, server_hostname="localhost", do_handshake_on_connect=False)
    cs.settimeout(0.05)
    start = time.perf_counter()
    try:
        cs.do_handshake()
        return {"result": "no exception"}
    except Exception as exc:  # noqa: BLE001
        ms = round((time.perf_counter() - start) * 1000, 1)
        return {"result": f"{type(exc).__name__}: {exc}", "elapsed_ms": ms}
    finally:
        a.close()
        b.close()


def case_ragged_eof_default():
    pair = TlsPair()
    try:
        pair.ss.shutdown(socket.SHUT_RDWR)
        time.sleep(0.05)
        pair.cs.settimeout(1)
        data = pair.cs.recv(16)
        return {"result": f"returned={len(data)} bytes eof={data == b''}"}
    finally:
        pair.close()


def case_ragged_eof_strict():
    pair = TlsPair(client_kwargs={"suppress_ragged_eofs": False})
    try:
        pair.ss.shutdown(socket.SHUT_RDWR)
        time.sleep(0.05)
        pair.cs.settimeout(1)
        try:
            pair.cs.recv(16)
            return {"result": "no exception"}
        except Exception as exc:  # noqa: BLE001
            return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        pair.close()


def case_close_notify_twice():
    pair = TlsPair()
    holder = {}

    def server():
        pair.ss.sendall(b"hi")
        pair.ss.unwrap()
        holder["ok"] = True

    thread = threading.Thread(target=server, daemon=True)
    thread.start()
    try:
        first = pair.cs.recv(8)
        after = pair.cs.recv(8)
        second = pair.cs.recv(8)
        return {"result": f"first={len(first)} after={len(after)} second={len(second)}"}
    finally:
        try:
            pair.cs.unwrap()
        except Exception:  # noqa: BLE001
            pass
        thread.join(1)
        pair.close()


def case_recv_into_wantread():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        idle_want_read(pair.cs)
        buffer = bytearray(16)
        try:
            pair.cs.recv_into(memoryview(buffer))
            return {"result": "no exception"}
        except Exception as exc:  # noqa: BLE001
            return {"result": f"{type(exc).__name__} errno={exc.errno} {exc}"}
    finally:
        pair.close()


def case_pending_after_recv1():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"A" * 100)
        pair.cs.setblocking(False)
        while True:
            try:
                first = pair.cs.recv(1)
                break
            except ssl.SSLWantReadError:
                select.select([pair.cs], [], [], 1)
        return {"result": f"first={len(first)} pending={pair.cs.pending()}"}
    finally:
        pair.close()


def case_unwrap_after_close_notify():
    pair = TlsPair()
    holder = {}

    def server():
        time.sleep(0.05)
        holder["raw"] = type(pair.ss.unwrap()).__name__

    try:
        pair.cs.setblocking(False)
        try:
            pair.cs.unwrap()
            first = "no exception"
        except ssl.SSLWantReadError:
            first = "SSLWantReadError"
        thread = threading.Thread(target=server, daemon=True)
        thread.start()
        select.select([pair.cs], [], [], 1)
        raw = pair.cs.unwrap()
        thread.join(1)
        return {"result": f"first={first} after={type(raw).__name__} server={holder.get('raw')}"}
    finally:
        pair.close()


def case_different_length_retry():
    pair = TlsPair()
    try:
        exc, sent = fill_want_write(pair.cs)
        try:
            pair.cs.send(b"z" * 1000)
            return {"result": "no exception"}
        except Exception as second:  # noqa: BLE001
            return {"result": f"first={type(exc).__name__} second={type(second).__name__} "
                              f"errno={second.errno} {second}"}
    finally:
        pair.close()


CASES = {name[len("case_"):]: func for name, func in list(globals().items())
         if name.startswith("case_")}


def main():
    name = sys.argv[1]
    row = CASES[name]()
    row["case"] = name
    print(__import__("json").dumps(row))


if __name__ == "__main__":
    main()
