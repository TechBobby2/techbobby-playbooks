"""The ASGI app the UvicornWorker cells serve."""
from __future__ import annotations

import asyncio
import time
import urllib.parse


async def app(scope, receive, send):
    if scope["type"] != "http":
        return
    path = scope.get("path", "/")
    query = urllib.parse.parse_qs(scope.get("query_string", b"").decode())
    if path == "/async-sleep":
        ms = int(query.get("ms", ["0"])[0])
        await asyncio.sleep(ms / 1000.0)
        body = f"awaited {ms}".encode()
    elif path == "/block-sleep":
        ms = int(query.get("ms", ["0"])[0])
        time.sleep(ms / 1000.0)
        body = f"blocked {ms}".encode()
    else:
        body = b"ok"
    await send({"type": "http.response.start", "status": 200,
                "headers": [(b"content-type", b"text/plain"),
                            (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})
