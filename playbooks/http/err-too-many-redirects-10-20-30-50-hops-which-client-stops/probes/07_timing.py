#!/usr/bin/env python3
"""Cost of an 8-hop redirect chain: 5 clients x 5 sessions x 5 runs = 125 timings."""
from __future__ import annotations

import asyncio
import json
import pathlib
import statistics
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "07_timing.json"
sys.path.insert(0, str(HERE))
import lab  # noqa: E402

SESSIONS = 5
RUNS = 5
HOPS = 8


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


def main() -> None:
    server, port = lab.serve("A")
    url = f"http://127.0.0.1:{port}/hop/{HOPS}"
    clients = {"urllib": time_urllib, "requests": time_requests, "httpx": time_httpx,
               "aiohttp": time_aiohttp, "curl": time_curl}
    record = {"meta": {"clients": 5, "sessions": SESSIONS, "runs_each": RUNS, "hops": HOPS,
                       "runs_per_client": SESSIONS * RUNS, "runs_total": SESSIONS * RUNS * 5},
              "cells": {}}
    for name, fn in clients.items():
        values = []
        for _session in range(SESSIONS):
            # warm the client once per session, outside the timed window
            fn(url)
            for _ in range(RUNS):
                t0 = time.perf_counter()
                fn(url)
                values.append(round((time.perf_counter() - t0) * 1000, 3))
        cell = {"values": values, "count": len(values),
                "median_ms": round(statistics.median(values), 3),
                "min_ms": min(values), "max_ms": max(values)}
        record["cells"][name] = cell
        print(name, cell["median_ms"], f"({cell['min_ms']}-{cell['max_ms']})")
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    server.shutdown()


if __name__ == "__main__":
    main()
