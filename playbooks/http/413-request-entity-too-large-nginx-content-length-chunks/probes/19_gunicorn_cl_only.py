"""Measure the old CONTENT_LENGTH-only WSGI app on Gunicorn 27.0.1 across a chunked 5 MiB body.

    python3 probes/19_gunicorn_cl_only.py    # writes results/19_gunicorn_cl_only.json

The app in wsgi_cl_app.py reads stream.read(int(CONTENT_LENGTH)) when the header is present
and stream.read(0) otherwise, so a chunked request returns 200 with received 0. The same
5 MiB body sent with Content-Length returns 200 with received 5,242,880. Each cell is
repeated 5 times; the chunked sender is the one probes/04_backends.py uses.
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import pathlib
import subprocess
import sys
import time

from common import free_port, repeat, save, wait_port

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("probe04", HERE / "04_backends.py")
probe04 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe04)

RUNS = 5
FIVE_MB = 5 * 1024 * 1024


class Gunicorn:
    def __init__(self, app: str) -> None:
        self.port = free_port()
        self.app = app
        self.proc = None

    def __enter__(self) -> "Gunicorn":
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "gunicorn", "-b", f"127.0.0.1:{self.port}",
             "--workers", "1", "--worker-class", "sync", "--chdir", str(HERE), self.app],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_port(self.port, timeout=8)
        deadline = time.time() + 8
        while time.time() < deadline:
            try:
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=1)
                conn.request("GET", "/health")
                conn.getresponse().read()
                conn.close()
                return self
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        raise RuntimeError("gunicorn did not start")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            time.sleep(0.1)


def post_cl(port: int, body: bytes) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("POST", "/upload", body=body)
        response = conn.getresponse()
        text = response.read().decode("utf-8", "replace")
        payload = json.loads(text)
        return {"status": response.status, "received": payload.get("received"),
                "read_mode": payload.get("read_mode")}
    finally:
        conn.close()


def main() -> None:
    cells: dict[str, dict] = {}
    with Gunicorn("wsgi_cl_app:app") as server:
        port = server.port
        cells["cl_only_chunked_5m"] = repeat(lambda: probe04.chunked(port, FIVE_MB), RUNS)
        cells["cl_only_content_length_5m"] = repeat(lambda: post_cl(port, b"x" * FIVE_MB), RUNS)
    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "five_mb": FIVE_MB, "app": "wsgi_cl_app:app (reads CONTENT_LENGTH bytes only)"},
        "cells": cells,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("19_gunicorn_cl_only.json", payload)
    for name, cell in cells.items():
        print(f"{name:28} status={cell.get('status')} received={cell.get('received')} "
              f"mode={cell.get('read_mode')} ident={cell.get('identical_runs')}/{RUNS}")


if __name__ == "__main__":
    main()
