"""A WSGI app whose import takes GPROBE_BOOT_MS milliseconds, to measure boot heartbeats."""
from __future__ import annotations

import os
import time

BOOT_MS = int(os.environ.get("GPROBE_BOOT_MS", "2500"))
time.sleep(BOOT_MS / 1000.0)


def app(environ, start_response):
    body = f"booted after {BOOT_MS}".encode()
    start_response("200 OK", [("Content-Type", "text/plain"),
                              ("Content-Length", str(len(body)))])
    return [body]
