"""Run one cell: a server behaviour and a client trigger on 127.0.0.1, then read both endpoints.

Every cell opens its own listener on an ephemeral port, connects one client, performs the
trigger, waits SETTLE_S, and reads the two endpoints from /proc/net/tcp by (server port,
client port). The functions close every socket they opened before returning.
"""
from __future__ import annotations

import asyncio
import pathlib
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "sandbox"))

import closewait as cw  # noqa: E402

SETTLE_S = 0.15
TCP_READY_S = 0.03
HANDLER_SLEEP_S = 0.5
HANDLER_CLOSE_AFTER_S = 0.1
RESET_BYTES = 100


def snapshot(server_port: int, client_port: int) -> dict:
    rows = cw.parse_proc_net_tcp()
    server, client = cw.find_pair(rows, server_port, client_port)

    def one(entries: list) -> dict:
        if not entries:
            return {"state": "none", "held": False, "inode": 0}
        entry = entries[0]
        return {"state": entry.state, "held": entry.held, "inode": entry.inode}

    return {"server": one(server), "client": one(client)}


def _open() -> tuple[socket.socket, int, socket.socket, socket.socket, int]:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    server_port = listener.getsockname()[1]
    client = socket.create_connection(("127.0.0.1", server_port), timeout=2)
    client.settimeout(2)
    conn, _ = listener.accept()
    conn.settimeout(2)
    client_port = client.getsockname()[1]
    return listener, server_port, client, conn, client_port


def _close(*objs) -> None:
    for obj in objs:
        try:
            obj.close()
        except OSError:
            pass


# --------------------------------------------------------------------- client_left
def hold_unread() -> dict:
    listener, sp, client, conn, cp = _open()
    client.sendall(b"hi")
    client.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    _close(conn, listener)
    return {**snap, "after": None, "extra": {}}


def hold_after_eof() -> dict:
    listener, sp, client, conn, cp = _open()
    seen_eof = threading.Event()

    def reader() -> None:
        try:
            while conn.recv(65536):
                pass
        except OSError:
            pass
        seen_eof.set()

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    client.sendall(b"hi")
    client.close()
    seen_eof.wait(2)
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    _close(conn, listener)
    thread.join(0.5)
    return {**snap, "after": None, "extra": {}}


def read_eof_then_close() -> dict:
    listener, sp, client, conn, cp = _open()
    done = threading.Event()

    def reader() -> None:
        try:
            while conn.recv(65536):
                pass
        except OSError:
            pass
        conn.close()
        done.set()

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()
    client.sendall(b"hi")
    client.close()
    done.wait(2)
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    _close(listener)
    thread.join(0.5)
    return {**snap, "after": None, "extra": {}}


# --------------------------------------------------------------------- server_left
def close_first() -> dict:
    listener, sp, client, conn, cp = _open()
    conn.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    extra = {"client_read": repr(client.recv(16))}
    _close(client, listener)
    return {**snap, "after": None, "extra": extra}


def shutdown_wr() -> dict:
    listener, sp, client, conn, cp = _open()
    conn.shutdown(socket.SHUT_WR)
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    extra = {"client_read": repr(client.recv(16))}
    _close(client, conn, listener)
    return {**snap, "after": None, "extra": extra}


def reset_unread() -> dict:
    listener, sp, client, conn, cp = _open()
    client.sendall(b"x" * RESET_BYTES)
    time.sleep(TCP_READY_S)
    conn.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    extra: dict = {}
    try:
        data = client.recv(16)
        extra["client_read"] = repr(data)
    except OSError as exc:
        extra["client_error"] = f"{type(exc).__name__}({exc.errno})"
    _close(client, listener)
    return {**snap, "after": None, "extra": extra}


def reset_after_client_close() -> dict:
    listener, sp, client, conn, cp = _open()
    client.sendall(b"x" * RESET_BYTES)
    client.close()
    time.sleep(TCP_READY_S)
    conn.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    _close(listener)
    return {**snap, "after": None, "extra": {}}


# --------------------------------------------------------------------- http.server
class _Ok(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:  # noqa: N802 - name required by BaseHTTPRequestHandler
        body = b"ok"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:
        pass


def _http_get(client: socket.socket) -> None:
    client.sendall(b"GET / HTTP/1.1\r\nHost: t\r\nConnection: keep-alive\r\n\r\n")
    buffer = b""
    while b"\r\n\r\n" not in buffer:
        buffer += client.recv(4096)
    head, _, rest = buffer.partition(b"\r\n\r\n")
    length = int(re.search(rb"content-length:\s*(\d+)", head, re.I).group(1))
    while len(rest) < length:
        rest += client.recv(4096)


def http_keepalive() -> dict:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Ok)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sp = server.server_address[1]
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    _http_get(client)
    client.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    server.shutdown()
    server.server_close()
    return {**snap, "after": None, "extra": {}}


def http_blocked_handler() -> dict:
    finished = threading.Event()

    class Slow(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:  # noqa: N802
            try:
                time.sleep(HANDLER_SLEEP_S)
                body = b"ok"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass
            finally:
                finished.set()

        def log_message(self, *args) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sp = server.server_address[1]
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    client.sendall(b"GET / HTTP/1.1\r\nHost: t\r\n\r\n")
    time.sleep(HANDLER_CLOSE_AFTER_S)
    client.close()
    time.sleep(SETTLE_S)
    during = snapshot(sp, cp)
    finished.wait(2)
    time.sleep(0.1)
    after = snapshot(sp, cp)
    _close(client)
    server.shutdown()
    server.server_close()
    return {**during, "after": after, "extra": {}}


# --------------------------------------------------------------------- asyncio
def _asyncio_cell(keep_open: bool) -> dict:
    loop = asyncio.new_event_loop()
    holder: dict = {}
    ready = threading.Event()

    class Protocol(asyncio.Protocol):
        def connection_made(self, transport) -> None:
            holder["transport"] = transport

        def data_received(self, data: bytes) -> None:
            pass

        def eof_received(self):
            return True if keep_open else None

    def run() -> None:
        asyncio.set_event_loop(loop)
        holder["server"] = loop.run_until_complete(
            loop.create_server(Protocol, "127.0.0.1", 0))
        ready.set()
        loop.run_forever()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    ready.wait(2)
    sp = holder["server"].sockets[0].getsockname()[1]
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    client.sendall(b"hi")
    time.sleep(0.05)
    client.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    transport = holder.get("transport")
    if transport is not None:
        loop.call_soon_threadsafe(transport.close)
    time.sleep(0.05)
    loop.call_soon_threadsafe(holder["server"].close)

    def stop() -> None:
        for task in asyncio.all_tasks(loop):
            task.cancel()
        loop.stop()

    loop.call_soon_threadsafe(stop)
    thread.join(1)
    loop.close()
    _close(client)
    return {**snap, "after": None, "extra": {}}


def asyncio_default() -> dict:
    return _asyncio_cell(False)


def asyncio_eof_true() -> dict:
    return _asyncio_cell(True)


# --------------------------------------------------------------------- process
def child_exit() -> dict:
    proc = subprocess.Popen([sys.executable, str(HERE / "holder.py")],
                            stdout=subprocess.PIPE, text=True)
    sp = int(proc.stdout.readline().strip())
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    time.sleep(0.05)
    client.sendall(b"hi")
    client.close()
    time.sleep(SETTLE_S)
    before = snapshot(sp, cp)
    owners = cw.find_owners(before["server"]["inode"]) if before["server"]["inode"] else []
    proc.terminate()
    proc.wait(timeout=5)
    time.sleep(0.05)
    after = snapshot(sp, cp)
    extra = {"owner_comm": owners[0][1] if owners else None,
             "owner_is_child": [owner[0] for owner in owners] == [proc.pid]}
    _close(client)
    return {**before, "after": after, "extra": extra}


# --------------------------------------------------------------------- backlog
def backlog_unaccepted() -> dict:
    """listen() only, accept() never called: the connection waits in the accept queue."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(16)
    sp = listener.getsockname()[1]
    client = socket.create_connection(("127.0.0.1", sp), timeout=2)
    client.settimeout(2)
    cp = client.getsockname()[1]
    client.sendall(b"hi")
    client.close()
    time.sleep(SETTLE_S)
    snap = snapshot(sp, cp)
    listen_rows = [row for row in cw.parse_proc_net_tcp()
                   if row.local_port == sp and row.state == "LISTEN"]
    ss = subprocess.run(["ss", "-tanp", "state", "close-wait"], capture_output=True,
                        text=True)
    ss_rows = [line for line in ss.stdout.splitlines() if str(sp) in line]
    extra = {"listen_port_present": bool(listen_rows),
             "server_inode": snap["server"]["inode"],
             "ss_row_found": bool(ss_rows),
             "ss_process_shown": any("pid=" in line for line in ss_rows)}
    listener.close()
    time.sleep(0.05)
    after = snapshot(sp, cp)
    _close(client)
    return {**snap, "after": after, "extra": extra}
