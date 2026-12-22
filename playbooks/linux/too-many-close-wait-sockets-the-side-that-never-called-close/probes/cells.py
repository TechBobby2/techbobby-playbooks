"""The 13 socket-state cells: what the server does, what the client does, and when."""
from __future__ import annotations

import harness

CELLS = [
    {
        "name": "hold_unread",
        "group": "client_left",
        "stack": "raw socket",
        "label": "Server accepts, never reads, never closes; client sends 2 bytes and closes",
        "trigger": "client send + close; server holds the accepted socket unread",
        "run": harness.hold_unread,
    },
    {
        "name": "hold_after_eof",
        "group": "client_left",
        "stack": "raw socket",
        "label": "Server reads to EOF (b''), then keeps the socket open; client sent and closed",
        "trigger": "client send + close; server reads b'' and keeps the fd",
        "run": harness.hold_after_eof,
    },
    {
        "name": "read_eof_then_close",
        "group": "client_left",
        "stack": "raw socket",
        "label": "Server reads to EOF (b''), then closes the socket",
        "trigger": "client send + close; server reads b'' and calls close()",
        "run": harness.read_eof_then_close,
    },
    {
        "name": "close_first",
        "group": "server_left",
        "stack": "raw socket",
        "label": "Server closes first; client stays open and has not read",
        "trigger": "server close() immediately; client keeps its fd open",
        "run": harness.close_first,
    },
    {
        "name": "shutdown_wr",
        "group": "server_left",
        "stack": "raw socket",
        "label": "Server calls shutdown(SHUT_WR) and keeps the socket open; client stays open",
        "trigger": "server shutdown(SHUT_WR); client keeps its fd open",
        "run": harness.shutdown_wr,
    },
    {
        "name": "reset_unread",
        "group": "server_left",
        "stack": "raw socket",
        "label": "Server closes while 100 client bytes sit unread; client stays open",
        "trigger": "client send 100 B; server close() without reading; client calls recv()",
        "run": harness.reset_unread,
    },
    {
        "name": "reset_after_client_close",
        "group": "server_left",
        "stack": "raw socket",
        "label": "Client sends 100 bytes and closes; server closes without reading them",
        "trigger": "client send 100 B + close; server close() without reading",
        "run": harness.reset_after_client_close,
    },
    {
        "name": "http_keepalive",
        "group": "http",
        "stack": "http.server, HTTP/1.1",
        "label": "ThreadingHTTPServer answers a keep-alive GET; client reads the response and closes",
        "trigger": "client GET + read + close; handler waits in readline for the next request",
        "run": harness.http_keepalive,
    },
    {
        "name": "http_blocked_handler",
        "group": "http",
        "stack": "http.server, HTTP/1.1",
        "label": "Handler sleeps 0.5 s before answering; client closes 0.1 s after the GET",
        "trigger": "client GET; 0.1 s later client close(); handler is still sleeping",
        "run": harness.http_blocked_handler,
    },
    {
        "name": "asyncio_default",
        "group": "asyncio",
        "stack": "asyncio.Protocol",
        "label": "asyncio.Protocol with the default eof_received() (returns None)",
        "trigger": "client sends, closes; loop calls eof_received() and closes the transport",
        "run": harness.asyncio_default,
    },
    {
        "name": "asyncio_eof_true",
        "group": "asyncio",
        "stack": "asyncio.Protocol",
        "label": "asyncio.Protocol whose eof_received() returns True",
        "trigger": "client sends, closes; protocol keeps the connection open after EOF",
        "run": harness.asyncio_eof_true,
    },
    {
        "name": "child_exit",
        "group": "process",
        "stack": "separate process",
        "label": "Child process accepts and holds a socket after the client closes, then exits",
        "trigger": "client send + close; child holds the fd; SIGTERM ends the child",
        "run": harness.child_exit,
    },
    {
        "name": "backlog_unaccepted",
        "group": "backlog",
        "stack": "raw socket (listen only)",
        "label": "Server listens and never calls accept(); client sends 2 bytes and closes",
        "trigger": "client send + close; the connection sits unaccepted in the listen backlog",
        "run": harness.backlog_unaccepted,
    },
]

BY_NAME = {cell["name"]: cell for cell in CELLS}


def grouping() -> dict[str, int]:
    groups: dict[str, int] = {}
    for cell in CELLS:
        groups[cell["group"]] = groups.get(cell["group"], 0) + 1
    return groups
