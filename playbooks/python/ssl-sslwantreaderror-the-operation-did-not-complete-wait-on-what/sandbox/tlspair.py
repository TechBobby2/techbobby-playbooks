"""A loopback TLS pair and the context builders the drivers share."""
from __future__ import annotations

import os
import socket
import ssl
import threading

CERT = os.environ.get("TLS_CERT", "scratch/c.pem")
KEY = os.environ.get("TLS_KEY", "scratch/k.pem")


def make_contexts(max_version=None):
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(CERT, KEY)
    client = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    client.check_hostname = False
    client.verify_mode = ssl.CERT_NONE
    if max_version is not None:
        server.maximum_version = max_version
        client.maximum_version = max_version
    return server, client


class TlsPair:
    """One client and one server SSLSocket over a loopback TCP connection.

    The server handshake runs in a background thread, the client handshake blocks in the
    constructor. Both sockets stay open, in blocking mode, until close() is called.
    """

    def __init__(self, max_version=None, tune=None, client_kwargs=None, server_kwargs=None):
        server_ctx, client_ctx = make_contexts(max_version)
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(4)
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.ss = None
        self.conn = None
        self.error = None
        self.server_thread = threading.Thread(
            target=self._serve, args=(server_ctx, tune, server_kwargs), daemon=True)
        self.server_thread.start()
        self.raw = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.raw.connect(self.listener.getsockname())
        self.cs = client_ctx.wrap_socket(self.raw, server_hostname="localhost",
                                         **(client_kwargs or {}))
        if not self.ready.wait(5):
            raise TimeoutError("server handshake did not finish")
        if self.error is not None:
            raise self.error

    def _serve(self, server_ctx, tune, server_kwargs):
        try:
            self.conn, _ = self.listener.accept()
            if tune is not None:
                tune(self.conn)
            self.ss = server_ctx.wrap_socket(self.conn, server_side=True,
                                             **(server_kwargs or {}))
            self.ready.set()
            self.stop.wait(30)
        except Exception as exc:  # noqa: BLE001 - carried to the constructor
            self.error = exc
            self.ready.set()

    def close(self):
        self.stop.set()
        for name in ("cs", "ss", "raw", "conn", "listener"):
            sock = getattr(self, name, None)
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
        self.server_thread.join(1)


def drain(sock, seconds=None, chunk=65536):
    """Read until EOF, timeout, or (with a timeout set on the socket) OSError."""
    total = 0
    while True:
        try:
            data = sock.recv(chunk)
        except (TimeoutError, ssl.SSLWantReadError, OSError):
            return total
        if not data:
            return total
        total += len(data)
