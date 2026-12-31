"""Recipes on top of sslwant: one request and reply, a read-until loop, a non-blocking drain."""
from __future__ import annotations

import ssl
import time

import sslwant


def request_reply(sock, payload: bytes, timeout: float = 5.0) -> bytes:
    """Send one request and return the first chunk (up to 64 KiB) of the reply."""
    sslwant.send_all(sock, payload, timeout=timeout)
    return sslwant.recv_some(sock, 65536, timeout=timeout)


def read_until(sock, marker: bytes, timeout: float = 5.0, limit: int = 1 << 20) -> bytes:
    """Read until the bytes end with marker, the peer closes, or limit bytes arrived."""
    deadline = time.monotonic() + timeout
    chunks = []
    total = 0
    while total < limit:
        left = max(0.0, deadline - time.monotonic())
        chunk = sslwant.recv_some(sock, min(65536, limit - total), timeout=left)
        if not chunk:
            raise EOFError(f"closed after {total} bytes without {marker!r}")
        chunks.append(chunk)
        total += len(chunk)
        if b"".join(chunks).endswith(marker):
            break
    return b"".join(chunks)


def drain_ready(sock) -> bytes:
    """Return what is already decrypted or in the kernel, without waiting."""
    out = []
    while sslwant.readable(sock, 0.0):
        try:
            chunk = sock.recv(65536)
        except ssl.SSLWantReadError:
            break
        if not chunk:
            break
        out.append(chunk)
    return b"".join(out)
