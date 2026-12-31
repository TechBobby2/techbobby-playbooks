"""Wait-and-retry helpers for non-blocking ssl.SSLSocket calls.

A non-blocking TLS socket raises ssl.SSLWantReadError or ssl.SSLWantWriteError when
OpenSSL cannot finish the call yet. The caller has to wait for that direction and repeat
the same call. These helpers do that, check sock.pending() before waiting on a read, and
turn a deadline that passes into TimeoutError.
"""
from __future__ import annotations

import selectors
import ssl
import time


def is_want_read(exc: BaseException) -> bool:
    return isinstance(exc, ssl.SSLWantReadError)


def is_want_write(exc: BaseException) -> bool:
    return isinstance(exc, ssl.SSLWantWriteError)


def classify(exc: BaseException) -> str:
    if isinstance(exc, ssl.SSLWantReadError):
        return "want_read"
    if isinstance(exc, ssl.SSLWantWriteError):
        return "want_write"
    if isinstance(exc, ssl.SSLEOFError):
        return "eof"
    if isinstance(exc, TimeoutError):
        return "timeout"
    if isinstance(exc, ssl.SSLError):
        return "ssl_error"
    if isinstance(exc, OSError):
        return "os_error"
    return "other"


def pending(sock) -> int:
    return sock.pending()


def _deadline(timeout: float | None) -> float | None:
    return None if timeout is None else time.monotonic() + timeout


def _left(deadline: float | None) -> float | None:
    if deadline is None:
        return None
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("ssl wait timed out")
    return left


def _remaining(deadline: float | None) -> float | None:
    return None if deadline is None else max(0.0, deadline - time.monotonic())


def wait_for(sock, write: bool = False, timeout: float | None = None) -> bool:
    selector = selectors.DefaultSelector()
    try:
        selector.register(sock, selectors.EVENT_WRITE if write else selectors.EVENT_READ)
        return bool(selector.select(timeout))
    finally:
        selector.close()


def readable(sock, timeout: float = 0.0) -> bool:
    if sock.pending() > 0:
        return True
    return wait_for(sock, write=False, timeout=timeout)


def wait_direction(sock, exc: BaseException, timeout: float | None = None) -> bool:
    if isinstance(exc, ssl.SSLWantReadError):
        return wait_for(sock, write=False, timeout=timeout)
    if isinstance(exc, ssl.SSLWantWriteError):
        return wait_for(sock, write=True, timeout=timeout)
    raise ValueError(f"not a want-read or want-write exception: {type(exc).__name__}")


def handshake(sock, timeout: float | None = None) -> None:
    deadline = _deadline(timeout)
    while True:
        try:
            sock.do_handshake()
            return
        except ssl.SSLWantReadError:
            if not wait_for(sock, write=False, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")
        except ssl.SSLWantWriteError:
            if not wait_for(sock, write=True, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")


def wrap_nonblocking(sock, context, server_hostname=None, server_side=False,
                     timeout: float | None = None):
    tls = context.wrap_socket(sock, server_hostname=server_hostname, server_side=server_side,
                              do_handshake_on_connect=False)
    tls.setblocking(False)
    handshake(tls, timeout)
    return tls


def unwrap(sock, timeout: float | None = None):
    deadline = _deadline(timeout)
    while True:
        try:
            return sock.unwrap()
        except ssl.SSLWantReadError:
            if not wait_for(sock, write=False, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")
        except ssl.SSLWantWriteError:
            if not wait_for(sock, write=True, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")


def recv_some(sock, size: int, timeout: float | None = None) -> bytes:
    deadline = _deadline(timeout)
    while True:
        try:
            return sock.recv(size)
        except ssl.SSLWantReadError:
            if not wait_for(sock, write=False, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")
        except ssl.SSLWantWriteError:
            if not wait_for(sock, write=True, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")


def recv_exact(sock, size: int, timeout: float | None = None) -> bytes:
    deadline = _deadline(timeout)
    chunks = []
    got = 0
    while got < size:
        chunk = recv_some(sock, size - got, timeout=_remaining(deadline))
        if not chunk:
            raise EOFError(f"closed after {got} of {size} bytes")
        chunks.append(chunk)
        got += len(chunk)
    return b"".join(chunks)


def send_all(sock, data, timeout: float | None = None) -> int:
    deadline = _deadline(timeout)
    view = memoryview(data).cast("B")
    sent = 0
    while sent < len(view):
        try:
            sent += sock.send(view[sent:])
        except ssl.SSLWantWriteError:
            if not wait_for(sock, write=True, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")
        except ssl.SSLWantReadError:
            if not wait_for(sock, write=False, timeout=_left(deadline)):
                raise TimeoutError("ssl wait timed out")
    return sent
