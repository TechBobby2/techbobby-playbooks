"""Time the two rejection paths and the module's decisions.

    python3 probes/12_timing.py    # writes results/12_timing.json
"""
from __future__ import annotations

import http.client
import pathlib
import socket
import statistics
import subprocess
import sys
import time
import urllib.request

from common import Backend, Nginx, free_port, save

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
if str(SANDBOX) not in sys.path:
    sys.path.insert(0, str(SANDBOX))
import payloadlimit as pl  # noqa: E402

SESSIONS = 5
ROUNDS = 9
BOUNDARY = 1024 * 1024


def measure(fn, calls: int) -> float:
    samples = []
    for _ in range(calls):
        started = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - started) / 1000.0)
    return statistics.median(samples)


def first_byte(port: int, expect: bool) -> None:
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    headers = (f"POST /upload HTTP/1.1\r\nHost: 127.0.0.1\r\n"
               f"Content-Length: {2 * BOUNDARY}\r\n")
    if expect:
        headers += "Expect: 100-continue\r\n"
    sock.sendall((headers + "\r\n").encode())
    sock.recv(4096)
    sock.close()


def post_full(port: int, size: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    conn.request("POST", "/upload", body=b"x" * size)
    response = conn.getresponse()
    response.read()
    conn.close()


def aiohttp_413(port: int) -> None:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    conn.request("POST", "/upload", body=b"x" * 1025)
    response = conn.getresponse()
    response.read()
    conn.close()


class AiohttpProcess:
    def __init__(self, max_size: int) -> None:
        self.port = free_port()
        self.max_size = max_size
        self.proc = None

    def __enter__(self) -> "AiohttpProcess":
        self.proc = subprocess.Popen(
            [sys.executable, str(HERE / "aiohttp_app.py"), str(self.port),
             str(self.max_size), "read"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 6
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health",
                                            timeout=0.5) as response:
                    if response.status == 200:
                        return self
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        raise RuntimeError("aiohttp server did not start")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def summarize(name: str, fn, calls: int) -> dict:
    rounds = []
    session_medians = []
    for _session in range(SESSIONS):
        session_rounds = []
        for _round in range(ROUNDS):
            value = measure(fn, calls)
            session_rounds.append(value)
        session_medians.append(statistics.median(session_rounds))
        rounds.extend(session_rounds)
    median = statistics.median(rounds)
    return {"median_us": median, "min_us": min(rounds), "max_us": max(rounds),
            "session_low_us": min(session_medians), "session_high_us": max(session_medians),
            "calls_per_round": calls, "rounds": len(rounds),
            "calls_per_s": int(round(1_000_000 / median)) if median > 0 else 0}


def main() -> None:
    cells: dict[str, dict] = {}
    body_nginx = ("<html>\r\n<head><title>413 Request Entity Too Large</title></head>\r\n"
                  "<body>\r\n<center><h1>413 Request Entity Too Large</h1></center>\r\n"
                  "<hr><center>nginx/1.26.3</center>\r\n</body>\r\n</html>\r\n")
    body_aiohttp = "Maximum request body size 1048576 exceeded."
    with Backend() as backend, Nginx(backend.port) as nginx, AiohttpProcess(1024) as aio:
        cells["nginx_413_header_only"] = summarize(
            "nginx_413_header_only", lambda: first_byte(nginx.port, False), 25)
        cells["nginx_413_expect"] = summarize(
            "nginx_413_expect", lambda: first_byte(nginx.port, True), 25)
        cells["nginx_1m_roundtrip"] = summarize(
            "nginx_1m_roundtrip", lambda: post_full(nginx.port, BOUNDARY), 5)
        cells["aiohttp_413_1025"] = summarize(
            "aiohttp_413_1025", lambda: aiohttp_413(aio.port), 25)
    cells["classify_413"] = summarize(
        "classify_413", lambda: pl.classify(413, body_nginx, "nginx/1.26.3"), 5000)
    cells["classify_aiohttp"] = summarize(
        "classify_aiohttp", lambda: pl.classify(413, body_aiohttp, ""), 5000)
    cells["explain_413"] = summarize(
        "explain_413", lambda: pl.explain(413, body_aiohttp, ""), 5000)
    cells["layer_plan_free"] = summarize(
        "layer_plan_free", lambda: pl.layer_plan("25m", 1048576, "free"), 5000)

    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "runs_total": len(cells) * SESSIONS * ROUNDS},
               "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save("12_timing.json", payload)
    for name, cell in cells.items():
        print(f"{name:24} median={cell['median_us']:.3f} us min={cell['min_us']:.3f} "
              f"max={cell['max_us']:.3f} session={cell['session_low_us']:.3f}-"
              f"{cell['session_high_us']:.3f} calls/s={cell['calls_per_s']}")


if __name__ == "__main__":
    main()
