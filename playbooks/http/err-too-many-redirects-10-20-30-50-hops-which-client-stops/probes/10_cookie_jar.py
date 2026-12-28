#!/usr/bin/env python3
"""Stored cookie (Set-Cookie into the client's jar) followed by a 302 to the same port and
to another port on 127.0.0.1. Separate from probes/05_headers.py, which sent a manual
Cookie header that is not a stored cookie."""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "10_cookie_jar.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

RUNS = 5
SET_COOKIE = "sid=1; Path=/"


def make_handler(tag: str):
    base = lab.make_handler(tag)

    class Handler(base):  # type: ignore[valid-type, misc]
        def _handle(self) -> None:
            if self.path == "/setcookie":
                with lab.LOCK:
                    lab.HITS[self.path] = lab.HITS.get(self.path, 0) + 1
                self._send(200, {"Set-Cookie": SET_COOKIE, "Content-Type": "text/plain"},
                           b"set\n")
                return
            super()._handle()

    return Handler


def serve(tag: str, host: str = "127.0.0.1"):
    from http.server import ThreadingHTTPServer
    import threading
    server = ThreadingHTTPServer((host, 0), make_handler(tag))
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def requests_jar(set_url: str, redirect_url: str) -> str | None:
    import requests
    session = requests.Session()
    session.get(set_url, timeout=15)
    return session.get(redirect_url, timeout=15).json()["cookie"]


def httpx_jar(set_url: str, redirect_url: str) -> str | None:
    import httpx
    with httpx.Client(follow_redirects=True, timeout=15) as client:
        client.get(set_url)
        return client.get(redirect_url).json()["cookie"]


def aiohttp_jar(set_url: str, redirect_url: str, unsafe: bool = False) -> str | None:
    import aiohttp

    async def go():
        jar = aiohttp.CookieJar(unsafe=True) if unsafe else aiohttp.CookieJar()
        async with aiohttp.ClientSession(cookie_jar=jar) as session:
            async with session.get(set_url, timeout=aiohttp.ClientTimeout(total=15)):
                pass
            async with session.get(redirect_url,
                                   timeout=aiohttp.ClientTimeout(total=15)) as response:
                return (await response.json())["cookie"]

    return asyncio.run(go())


def urllib_jar(set_url: str, redirect_url: str) -> str | None:
    import urllib.request
    jar = urllib.request.HTTPCookieProcessor()
    opener = urllib.request.build_opener(jar)
    opener.open(set_url, timeout=15).read()
    with opener.open(redirect_url, timeout=15) as response:
        return json.loads(response.read())["cookie"]


def curl_jar(set_url: str, redirect_url: str) -> str | None:
    with tempfile.NamedTemporaryFile(suffix=".txt", delete=False) as handle:
        jar_path = handle.name
    try:
        subprocess.run(["curl", "-sS", "-c", jar_path, "-o", "/dev/null", set_url],
                       capture_output=True, timeout=30)
        done = subprocess.run(["curl", "-sS", "-L", "-b", jar_path, redirect_url],
                              capture_output=True, text=True, timeout=30)
        return json.loads(done.stdout)["cookie"]
    finally:
        pathlib.Path(jar_path).unlink(missing_ok=True)


CLIENTS = {
    "requests": requests_jar,
    "httpx": httpx_jar,
    "aiohttp_default": lambda s, r: aiohttp_jar(s, r, unsafe=False),
    "aiohttp_unsafe": lambda s, r: aiohttp_jar(s, r, unsafe=True),
    "urllib": urllib_jar,
    "curl": curl_jar,
}


def main() -> None:
    server_a, port_a = serve("A")
    server_b, port_b = serve("B")
    set_url = f"http://127.0.0.1:{port_a}/setcookie"
    targets = {
        "same_port": f"http://127.0.0.1:{port_a}/r/302/127.0.0.1:{port_a}/echo",
        "other_port": f"http://127.0.0.1:{port_a}/r/302/127.0.0.1:{port_b}/echo",
    }
    record = {"meta": {"runs_each": RUNS, "set_cookie": SET_COOKIE, "code": 302,
                       "host": "127.0.0.1", "port_a": port_a, "port_b": port_b},
              "cells": {}}
    for name, fn in CLIENTS.items():
        record["cells"][name] = {}
        for label, url in targets.items():
            values = [fn(set_url, url) for _ in range(RUNS)]
            record["cells"][name][label] = {
                "cookie": values[0],
                "cookie_present": values[0] is not None,
                "identical": values.count(values[0]),
            }
            print(f"{name:16} {label:10} cookie={values[0]!r} identical={values.count(values[0])}/{RUNS}")
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    server_a.shutdown()
    server_b.shutdown()


if __name__ == "__main__":
    main()
