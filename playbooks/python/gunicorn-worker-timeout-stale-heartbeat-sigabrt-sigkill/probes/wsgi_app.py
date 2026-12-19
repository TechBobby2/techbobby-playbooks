"""The WSGI app the gunicorn probes serve.

Endpoints:
    /ok                 answers at once
    /sleep?ms=N         sleeps N milliseconds inside the request, then answers
    /partial            sends headers announcing 1000 bytes, writes 10, then sleeps 3000 ms
    /ignore-abort       ignores SIGABRT for the rest of the request, then sleeps 3000 ms
    /catch-abort        catches SIGABRT, records it to $GPROBE_ABORT_LOG, exits with 42
    /c-block?n=27       one C-level regex call that holds the GIL while it backtracks
"""
from __future__ import annotations

import json
import os
import re
import signal
import time
import urllib.parse

BODY = b"ok"
C_BLOCK = re.compile(r"(a+)+$")


def _query(environ: dict) -> dict:
    return urllib.parse.parse_qs(environ.get("QUERY_STRING", ""))


def app(environ, start_response):
    path = environ.get("PATH_INFO", "/")
    if path == "/ok":
        start_response("200 OK", [("Content-Type", "text/plain"),
                                  ("Content-Length", str(len(BODY)))])
        return [BODY]

    if path == "/sleep":
        ms = int(_query(environ).get("ms", ["0"])[0])
        time.sleep(ms / 1000.0)
        body = f"slept {ms}".encode()
        start_response("200 OK", [("Content-Type", "text/plain"),
                                  ("Content-Length", str(len(body)))])
        return [body]

    if path == "/partial":
        start_response("200 OK", [("Content-Type", "text/plain"),
                                  ("Content-Length", "1000")])
        first = b"0123456789"
        time.sleep(0.05)
        # Return an iterator so the ten bytes reach the socket before the sleep.
        def stream():
            yield first
            time.sleep(3.0)
            yield b"x" * 990
        return stream()

    if path == "/c-block":
        # sre's backtracking runs in C and never releases the GIL: the subject of n a's
        # followed by b fails the match after exponential work (n=27 is about 3.7 s).
        n = int(_query(environ).get("n", ["27"])[0])
        C_BLOCK.match("a" * n + "b")
        body = f"blocked {n}".encode()
        start_response("200 OK", [("Content-Type", "text/plain"),
                                  ("Content-Length", str(len(body)))])
        return [body]

    if path == "/ignore-abort":
        signal.signal(signal.SIGABRT, signal.SIG_IGN)
        time.sleep(3.0)
        start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2")])
        return [BODY]

    if path == "/catch-abort":
        log_path = os.environ["GPROBE_ABORT_LOG"]

        def handler(signum, frame):
            record = {"signum": signum, "t": time.monotonic(),
                      "pid": os.getpid()}
            with open(log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
            os._exit(42)

        signal.signal(signal.SIGABRT, handler)
        time.sleep(3.0)
        start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", "2")])
        return [BODY]

    start_response("404 Not Found", [("Content-Type", "text/plain"), ("Content-Length", "9")])
    return [b"not found"]
