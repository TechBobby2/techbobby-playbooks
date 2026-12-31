from __future__ import annotations

import select
import socket
import ssl
import threading
import time

import pytest

import recipes
import snippet_select
import sslwant
from tlspair import TlsPair, make_contexts


def idle_pair():
    pair = TlsPair()
    pair.cs.setblocking(False)
    while True:
        try:
            pair.cs.recv(1)
        except ssl.SSLWantReadError:
            if not select.select([pair.cs], [], [], 0)[0]:
                return pair


def test_classify():
    assert sslwant.classify(ssl.SSLWantReadError(2, "x")) == "want_read"
    assert sslwant.classify(ssl.SSLWantWriteError(3, "x")) == "want_write"
    assert sslwant.classify(ssl.SSLEOFError(8, "x")) == "eof"
    assert sslwant.classify(TimeoutError("x")) == "timeout"
    assert sslwant.classify(ssl.SSLError(1, "x")) == "ssl_error"
    assert sslwant.classify(OSError(5, "x")) == "os_error"
    assert sslwant.classify(ValueError("x")) == "other"


def test_is_want_helpers():
    assert sslwant.is_want_read(ssl.SSLWantReadError(2, "x"))
    assert not sslwant.is_want_read(ssl.SSLWantWriteError(3, "x"))
    assert sslwant.is_want_write(ssl.SSLWantWriteError(3, "x"))
    assert not sslwant.is_want_write(ssl.SSLWantReadError(2, "x"))


def test_wait_direction_read_times_out():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        with pytest.raises(ssl.SSLWantReadError) as caught:
            pair.cs.recv(1)
        start = time.perf_counter()
        ready = sslwant.wait_direction(pair.cs, caught.value, timeout=0.02)
        elapsed = time.perf_counter() - start
        assert ready is False
        assert 0.015 <= elapsed <= 0.15
    finally:
        pair.close()


def test_wait_direction_write_is_ready():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        assert sslwant.wait_direction(pair.cs, ssl.SSLWantWriteError(3, "x"), 0.05) is True
    finally:
        pair.close()


def test_wait_direction_rejects_other_exceptions():
    pair = TlsPair()
    try:
        with pytest.raises(ValueError, match="not a want-read"):
            sslwant.wait_direction(pair.cs, ValueError("x"), 0.01)
    finally:
        pair.close()


def test_pending_after_recv_one():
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
        assert first == b"A"
        assert sslwant.pending(pair.cs) == 99
    finally:
        pair.close()


def test_readable_checks_pending_and_recv_some_returns_at_once():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"A" * 100)
        pair.cs.setblocking(False)
        while True:
            try:
                pair.cs.recv(1)
                break
            except ssl.SSLWantReadError:
                select.select([pair.cs], [], [], 1)
        assert select.select([pair.cs], [], [], 0)[0] == []
        assert sslwant.readable(pair.cs) is True
        start = time.perf_counter()
        rest = sslwant.recv_some(pair.cs, 100)
        assert rest == b"A" * 99
        assert (time.perf_counter() - start) < 0.05
    finally:
        pair.close()


def test_wait_for_timeout_and_ready():
    pair = idle_pair()
    try:
        start = time.perf_counter()
        assert sslwant.wait_for(pair.cs, write=False, timeout=0.02) is False
        assert (time.perf_counter() - start) >= 0.015
        threading.Timer(0.02, lambda: pair.ss.sendall(b"hi")).start()
        assert sslwant.wait_for(pair.cs, write=False, timeout=1.0) is True
        assert sslwant.recv_some(pair.cs, 10, timeout=1.0) == b"hi"
    finally:
        pair.close()


def test_handshake_nonblocking_socketpair():
    server_ctx, client_ctx = make_contexts()
    a, b = socket.socketpair()
    seen = {}

    def serve():
        ss = server_ctx.wrap_socket(a, server_side=True)
        seen["version"] = ss.version()
        time.sleep(0.3)
        ss.close()

    threading.Thread(target=serve, daemon=True).start()
    cs = client_ctx.wrap_socket(b, server_hostname="localhost", do_handshake_on_connect=False)
    cs.setblocking(False)
    sslwant.handshake(cs, timeout=2.0)
    assert cs.version() == "TLSv1.3"
    for _ in range(50):
        if "version" in seen:
            break
        time.sleep(0.01)
    assert seen.get("version") == "TLSv1.3"


def test_handshake_timeout():
    _, client_ctx = make_contexts()
    a, b = socket.socketpair()
    try:
        cs = client_ctx.wrap_socket(b, server_hostname="localhost",
                                    do_handshake_on_connect=False)
        cs.setblocking(False)
        with pytest.raises(TimeoutError):
            sslwant.handshake(cs, timeout=0.05)
    finally:
        a.close()


def test_wrap_nonblocking():
    server_ctx, client_ctx = make_contexts()
    a, b = socket.socketpair()

    def serve():
        ss = server_ctx.wrap_socket(a, server_side=True)
        time.sleep(0.2)
        ss.close()

    threading.Thread(target=serve, daemon=True).start()
    cs = sslwant.wrap_nonblocking(b, client_ctx, server_hostname="localhost", timeout=2.0)
    assert isinstance(cs, ssl.SSLSocket)
    assert cs.getblocking() is False
    assert cs.version() == "TLSv1.3"


def test_recv_some_timeout():
    pair = idle_pair()
    try:
        with pytest.raises(TimeoutError, match="ssl wait timed out"):
            sslwant.recv_some(pair.cs, 10, timeout=0.05)
    finally:
        pair.close()


def test_recv_exact_gathers_chunks():
    pair = TlsPair()
    payload = b"0123456789" * 30

    def sender():
        for index in range(0, len(payload), 100):
            time.sleep(0.005)
            pair.ss.sendall(payload[index:index + 100])

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=sender, daemon=True).start()
        assert sslwant.recv_exact(pair.cs, len(payload), timeout=2.0) == payload
    finally:
        pair.close()


def test_recv_exact_eof():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"x" * 50)
        time.sleep(0.05)
        pair.ss.close()
        pair.cs.setblocking(False)
        with pytest.raises(EOFError, match="closed after 50 of 100 bytes"):
            sslwant.recv_exact(pair.cs, 100, timeout=1.0)
    finally:
        pair.close()


def test_send_all_moves_a_megabyte():
    pair = TlsPair()
    payload = b"0123456789abcdef" * 65536
    received = {}

    def echo():
        pair.ss.settimeout(5)
        total = 0
        while total < len(payload):
            chunk = pair.ss.recv(65536)
            if not chunk:
                break
            total += len(chunk)
            pair.ss.sendall(chunk)
        received["bytes"] = total

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=echo, daemon=True).start()
        assert sslwant.send_all(pair.cs, payload, timeout=10.0) == len(payload)
        assert sslwant.recv_exact(pair.cs, len(payload), timeout=10.0) == payload
    finally:
        pair.close()


def test_send_all_times_out_on_a_stalled_peer():
    pair = idle_pair()
    try:
        with pytest.raises(TimeoutError):
            sslwant.send_all(pair.cs, b"x" * (4 * 1024 * 1024), timeout=0.1)
    finally:
        pair.close()


def test_recipe_request_reply():
    pair = TlsPair()

    def echo():
        pair.ss.settimeout(5)
        data = pair.ss.recv(65536)
        pair.ss.sendall(b"pong:" + data)

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=echo, daemon=True).start()
        assert recipes.request_reply(pair.cs, b"hello", timeout=2.0) == b"pong:hello"
    finally:
        pair.close()


def test_recipe_read_until_marker():
    pair = TlsPair()

    def sender():
        pair.ss.sendall(b"line one\n")
        time.sleep(0.01)
        pair.ss.sendall(b"line two\nEND")

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=sender, daemon=True).start()
        body = recipes.read_until(pair.cs, b"\nEND", timeout=2.0)
        assert body == b"line one\nline two\nEND"
    finally:
        pair.close()


def test_recipe_drain_ready_returns_pending_bytes_only():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"B" * 50)
        pair.cs.setblocking(False)
        while True:
            try:
                pair.cs.recv(1)
                break
            except ssl.SSLWantReadError:
                select.select([pair.cs], [], [], 1)
        assert recipes.drain_ready(pair.cs) == b"B" * 49
        assert recipes.drain_ready(pair.cs) == b""
    finally:
        pair.close()


def test_echo_round_trips():
    pair = TlsPair()
    payload = bytes(range(256)) * 2
    trips = 20

    def echo():
        pair.ss.settimeout(5)
        total = 0
        while total < len(payload) * trips:
            chunk = pair.ss.recv(65536)
            if not chunk:
                break
            total += len(chunk)
            pair.ss.sendall(chunk)

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=echo, daemon=True).start()
        for _ in range(trips):
            sslwant.send_all(pair.cs, payload, timeout=5.0)
            assert sslwant.recv_exact(pair.cs, len(payload), timeout=5.0) == payload
    finally:
        pair.close()


def test_read_until_respects_limit():
    pair = TlsPair()

    def sender():
        pair.ss.sendall(b"x" * 200)

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=sender, daemon=True).start()
        body = recipes.read_until(pair.cs, b"END", timeout=0.5, limit=50)
        assert len(body) == 50
    finally:
        pair.close()


def test_recv_exact_zero_timeout_reads_pending():
    pair = TlsPair()
    try:
        pair.ss.sendall(b"z" * 10)
        pair.cs.setblocking(False)
        while True:
            try:
                first = pair.cs.recv(1)
                break
            except ssl.SSLWantReadError:
                select.select([pair.cs], [], [], 1)
        assert first == b"z"
        assert sslwant.recv_exact(pair.cs, 9, timeout=0.0) == b"z" * 9
    finally:
        pair.close()


def test_unwrap_helper_waits_for_close_notify():
    pair = TlsPair()

    def server():
        time.sleep(0.05)
        pair.ss.unwrap()

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=server, daemon=True).start()
        raw = sslwant.unwrap(pair.cs, timeout=2.0)
        assert type(raw).__name__ == "SSLSocket"
        assert getattr(raw, "_sslobj", "missing") is None
    finally:
        pair.close()


def test_recv_some_propagates_ssl_eof():
    pair = TlsPair(client_kwargs={"suppress_ragged_eofs": False})
    try:
        pair.ss.shutdown(socket.SHUT_RDWR)
        time.sleep(0.05)
        pair.cs.setblocking(False)
        with pytest.raises(ssl.SSLEOFError):
            sslwant.recv_some(pair.cs, 10, timeout=1.0)
    finally:
        pair.close()


def test_wait_direction_flips_after_peer_drains():
    pair = TlsPair()
    try:
        pair.cs.setblocking(False)
        chunk = b"x" * 16384
        with pytest.raises(ssl.SSLWantWriteError) as caught:
            while True:
                pair.cs.send(chunk)
        assert sslwant.wait_direction(pair.cs, caught.value, 0.02) is False

        def drainer():
            pair.ss.settimeout(1.0)
            while True:
                try:
                    if not pair.ss.recv(65536):
                        break
                except (TimeoutError, OSError):
                    break

        threading.Thread(target=drainer, daemon=True).start()
        assert sslwant.wait_direction(pair.cs, caught.value, 1.0) is True
    finally:
        pair.close()


def test_recv_exact_timeout_midstream():
    pair = TlsPair()

    def sender():
        pair.ss.sendall(b"x" * 50)

    try:
        pair.cs.setblocking(False)
        threading.Thread(target=sender, daemon=True).start()
        with pytest.raises(TimeoutError, match="ssl wait timed out"):
            sslwant.recv_exact(pair.cs, 100, timeout=0.1)
    finally:
        pair.close()


def test_deadline_helpers():
    assert sslwant._deadline(None) is None
    assert sslwant._left(None) is None
    assert sslwant._remaining(None) is None
    deadline = sslwant._deadline(0.05)
    assert 0 < sslwant._left(deadline) <= 0.05
    assert sslwant._remaining(deadline) >= 0
    time.sleep(0.06)
    with pytest.raises(TimeoutError):
        sslwant._left(deadline)
    assert sslwant._remaining(deadline) == 0.0


def test_recv_wait_deadline_shrinks(monkeypatch):
    class WantRead:
        def recv(self, size):
            raise ssl.SSLWantReadError(2, "The operation did not complete (read)")

    sock = WantRead()
    seen = []

    def fake_select(read, write, error, timeout):
        seen.append(timeout)
        if len(seen) < 3:
            time.sleep(0.02)
            return ([sock], [], [])
        return ([], [], [])

    monkeypatch.setattr(snippet_select.select, "select", fake_select)
    start = time.perf_counter()
    with pytest.raises(TimeoutError):
        snippet_select.recv_wait(sock, timeout=0.1)
    elapsed = time.perf_counter() - start
    assert len(seen) == 3
    assert 0 < seen[0] <= 0.1
    assert seen[2] < seen[0] - 0.03
    assert elapsed < 0.1
