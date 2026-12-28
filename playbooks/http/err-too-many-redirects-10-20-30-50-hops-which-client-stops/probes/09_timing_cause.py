#!/usr/bin/env python3
"""Why an 8-hop chain costs ~2.6 ms in urllib and ~44-48 ms in the other four clients.

Same chain server as 07_timing, run twice: once as written (Nagle on the socket) and once
with TCP_NODELAY set on every accepted socket (disable_nagle_algorithm = True). Also counts
TCP connections and records the Connection request header each client sends, times a single
200 (/hop/0), and records the median at every chain length 0..8.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import statistics
import subprocess
import sys
import threading
import time
from http.server import ThreadingHTTPServer

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_timing_cause.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

SESSIONS = 3
RUNS = 3
HOPS = 8

CONNECTIONS = {"count": 0}
CONN_LOCK = threading.Lock()
CONN_HEADERS: list[dict] = []


def make_server(nodelay: bool, host: str = "127.0.0.1"):
    base = lab.make_handler("A")

    class Counting(base):  # type: ignore[valid-type, misc]
        disable_nagle_algorithm = nodelay

        def setup(self) -> None:
            with CONN_LOCK:
                CONNECTIONS["count"] += 1
            super().setup()

        def _handle(self) -> None:
            with CONN_LOCK:
                CONN_HEADERS.append({"path": self.path,
                                     "connection": self.headers.get("Connection"),
                                     "client": self.headers.get("User-Agent", "")[:40]})
            super()._handle()

    server = ThreadingHTTPServer((host, 0), Counting)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, port


def time_urllib(url: str) -> bool:
    import urllib.request
    t0 = time.perf_counter()
    urllib.request.urlopen(url, timeout=15).read()
    return time.perf_counter() - t0 > 0


def time_requests(url: str) -> bool:
    import requests
    t0 = time.perf_counter()
    requests.get(url, timeout=15)
    return time.perf_counter() - t0 > 0


def time_httpx(url: str) -> bool:
    import httpx
    with httpx.Client(follow_redirects=True, timeout=15) as client:
        t0 = time.perf_counter()
        client.get(url)
        return time.perf_counter() - t0 > 0


def time_aiohttp(url: str) -> bool:
    import aiohttp

    async def go():
        async with aiohttp.ClientSession() as session:
            t0 = time.perf_counter()
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as response:
                await response.read()
            return time.perf_counter() - t0 > 0

    return asyncio.run(go())


def time_curl(url: str) -> bool:
    t0 = time.perf_counter()
    subprocess.run(["curl", "-sS", "-L", "-o", "/dev/null", url],
                   capture_output=True, timeout=30)
    return time.perf_counter() - t0 > 0


def time_curl_spawn() -> bool:
    t0 = time.perf_counter()
    subprocess.run(["curl", "--version"], capture_output=True, timeout=30)
    return time.perf_counter() - t0 > 0


CLIENTS = {"urllib": time_urllib, "requests": time_requests, "httpx": time_httpx,
           "aiohttp": time_aiohttp, "curl": time_curl}


def summarise(values: list[float]) -> dict:
    return {"values": values, "count": len(values),
            "median_ms": round(statistics.median(values), 3),
            "min_ms": min(values), "max_ms": max(values)}


def measure(fn, url: str) -> dict:
    values = []
    for _session in range(SESSIONS):
        fn(url)
        for _ in range(RUNS):
            t0 = time.perf_counter()
            fn(url)
            values.append(round((time.perf_counter() - t0) * 1000, 3))
    return summarise(values)


def connections_for(fn, url: str) -> dict:
    lab.reset()
    with CONN_LOCK:
        CONNECTIONS["count"] = 0
        CONN_HEADERS.clear()
    fn(url)
    with CONN_LOCK:
        return {"connections": CONNECTIONS["count"],
                "requests": sum(1 for row in CONN_HEADERS if row["path"].startswith("/hop/")),
                "connection_headers": sorted({row["connection"] for row in CONN_HEADERS},
                                             key=lambda value: str(value))}


def body_wait(port: int, hops: int) -> dict:
    """requests, stream=True: split the wait into response headers and the body bytes."""
    import requests
    headers_ms: list[float] = []
    body_ms: list[float] = []
    url = f"http://127.0.0.1:{port}/hop/{hops}"
    for _ in range(7):
        t0 = time.perf_counter()
        response = requests.get(url, stream=True, timeout=15)
        t1 = time.perf_counter()
        response.content
        t2 = time.perf_counter()
        headers_ms.append(round((t1 - t0) * 1000, 3))
        body_ms.append(round((t2 - t1) * 1000, 3))
    return {"headers_median_ms": round(statistics.median(headers_ms), 3),
            "body_median_ms": round(statistics.median(body_ms), 3),
            "headers_values": headers_ms, "body_values": body_ms}


def main() -> None:
    servers = {name: make_server(nodelay) for name, nodelay in
               (("default", False), ("nodelay", True))}
    record: dict = {"meta": {"sessions": SESSIONS, "runs_each": RUNS,
                             "runs_per_client": SESSIONS * RUNS, "hops": HOPS,
                             "servers": ["default", "nodelay"]},
                    "chain8": {}, "hop0": {}, "connections": {}}
    for name, fn in CLIENTS.items():
        record["chain8"][name] = {}
        record["hop0"][name] = {}
        for server_name, (_server, port) in servers.items():
            record["chain8"][name][server_name] = measure(fn, f"http://127.0.0.1:{port}/hop/{HOPS}")
            record["hop0"][name][server_name] = measure(fn, f"http://127.0.0.1:{port}/hop/0")
        _server, port = servers["default"]
        record["connections"][name] = connections_for(fn, f"http://127.0.0.1:{port}/hop/{HOPS}")
    spawn_values = []
    time_curl_spawn()
    for _ in range(15):
        t0 = time.perf_counter()
        time_curl_spawn()
        spawn_values.append(round((time.perf_counter() - t0) * 1000, 3))
    record["curl_spawn"] = summarise(spawn_values)
    # Where the 40 ms appears: one timed run at each chain length 0..8 on the default server.
    record["hop_curve"] = {}
    for name, fn in CLIENTS.items():
        curve = {}
        for hops in range(0, HOPS + 1):
            url = f"http://127.0.0.1:{servers['default'][1]}/hop/{hops}"
            fn(url)
            values = []
            for _ in range(5):
                t0 = time.perf_counter()
                fn(url)
                values.append(round((time.perf_counter() - t0) * 1000, 3))
            curve[str(hops)] = round(statistics.median(values), 3)
        record["hop_curve"][name] = curve
    record["body_wait"] = {"hop0": body_wait(servers["default"][1], 0),
                           "hop1": body_wait(servers["default"][1], 1),
                           "hop1_nodelay": body_wait(servers["nodelay"][1], 1)}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    for name in CLIENTS:
        d = record["chain8"][name]
        z = record["hop0"][name]
        c = record["connections"][name]
        print(f"{name:8} chain8 default={d['default']['median_ms']:7.3f} "
              f"nodelay={d['nodelay']['median_ms']:7.3f} | hop0 default={z['default']['median_ms']:7.3f} "
              f"nodelay={z['nodelay']['median_ms']:7.3f} | conns={c['connections']} "
              f"requests={c['requests']} Connection={c['connection_headers']}")
    print("curl spawn median", record["curl_spawn"]["median_ms"])
    for name, curve in record["hop_curve"].items():
        print("curve", name, curve)
    for name, row in record["body_wait"].items():
        print("body_wait", name, "headers", row["headers_median_ms"],
              "body", row["body_median_ms"])
    for server, _port in servers.values():
        server.shutdown()


if __name__ == "__main__":
    main()
