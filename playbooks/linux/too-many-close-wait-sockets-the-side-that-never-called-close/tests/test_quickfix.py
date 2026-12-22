"""The quick fix wrapper: reads to EOF, closes on a normal return and on an exception."""
from __future__ import annotations

import socket
import threading
import time

import pytest

import quickfix


def test_reads_until_eof_and_closes():
    left, right = socket.socketpair()
    got = []

    def server():
        quickfix.serve(left, got.append)

    thread = threading.Thread(target=server)
    thread.start()
    right.sendall(b"hello")
    right.shutdown(socket.SHUT_WR)
    thread.join(2)
    assert not thread.is_alive()
    assert got == [b"hello"]
    assert left.fileno() == -1      # closed by the wrapper
    right.close()


def test_closes_when_handler_raises():
    left, right = socket.socketpair()

    def boom(chunk):
        raise ValueError("handler failed")

    def server():
        with pytest.raises(ValueError):
            quickfix.serve(left, boom)

    thread = threading.Thread(target=server)
    thread.start()
    time.sleep(0.02)
    right.sendall(b"x")
    thread.join(2)
    assert not thread.is_alive()
    assert left.fileno() == -1      # finally ran
    right.close()
