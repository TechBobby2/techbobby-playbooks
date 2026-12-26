"""Measure FastAPI's Form() path against await request.form(max_part_size=...).

    python3 probes/20_fastapi_form.py    # writes results/20_fastapi_form.json
"""
from __future__ import annotations

import http.client
import inspect
import json
import pathlib
import subprocess
import sys
import time
import urllib.request

from common import free_port, repeat, save

import fastapi
from fastapi import Form

HERE = pathlib.Path(__file__).resolve().parent
RUNS = 5
ONE_MB = 1024 * 1024
TWO_MB = 2 * 1024 * 1024
BOUNDARY = "----tb92formboundary"


class Uvicorn:
    def __init__(self, app: str) -> None:
        self.port = free_port()
        self.app = app
        self.proc = None

    def __enter__(self) -> "Uvicorn":
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", f"{self.app}:app", "--host", "127.0.0.1",
             "--port", str(self.port), "--log-level", "warning", "--app-dir", str(HERE)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + 8
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health",
                                            timeout=0.5) as response:
                    if response.status == 200:
                        return self
            except Exception:                                  # noqa: BLE001
                time.sleep(0.05)
        raise RuntimeError(f"uvicorn {self.app} did not start")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            time.sleep(0.1)


def multipart_field(value: bytes, name: str = "field") -> bytes:
    return (f"--{BOUNDARY}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n"
            .encode() + value + f"\r\n--{BOUNDARY}--\r\n".encode())


def post(port: int, path: str, body: bytes, content_type: str) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("POST", path, body=body, headers={"Content-Type": content_type})
        response = conn.getresponse()
        raw = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(raw.encode()), "body": raw[:160]}
        try:
            payload = json.loads(raw)
        except Exception:                                      # noqa: BLE001
            payload = None
        if isinstance(payload, dict):
            if "detail" in payload:
                record["detail"] = payload["detail"]
            if "field_bytes" in payload:
                record["field_bytes"] = payload["field_bytes"]
            if "fields" in payload:
                record["fields"] = payload["fields"]
        return record
    finally:
        conn.close()


def main() -> None:
    multipart_type = f"multipart/form-data; boundary={BOUNDARY}"
    cells: dict[str, dict] = {}
    with Uvicorn("fastapi_form_app") as server:
        port = server.port
        cells["form_param_text_1m"] = repeat(
            lambda: post(port, "/form_param", multipart_field(b"x" * ONE_MB), multipart_type),
            RUNS)
        cells["form_param_text_1m_plus1"] = repeat(
            lambda: post(port, "/form_param", multipart_field(b"x" * (ONE_MB + 1)),
                         multipart_type), RUNS)
        cells["request_form_default_1m_plus1"] = repeat(
            lambda: post(port, "/form_default", multipart_field(b"x" * (ONE_MB + 1)),
                         multipart_type), RUNS)
        cells["request_form_2m_text_1m_plus1"] = repeat(
            lambda: post(port, "/form_2m", multipart_field(b"x" * (ONE_MB + 1)),
                         multipart_type), RUNS)
        cells["request_form_2m_text_2m"] = repeat(
            lambda: post(port, "/form_2m", multipart_field(b"x" * TWO_MB), multipart_type),
            RUNS)
        cells["request_form_2m_text_2m_plus1"] = repeat(
            lambda: post(port, "/form_2m", multipart_field(b"x" * (TWO_MB + 1)),
                         multipart_type), RUNS)

    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "server": "uvicorn", "fastapi": fastapi.__version__,
                 "default_max_part_size": ONE_MB, "raised_max_part_size": TWO_MB,
                 "boundary": ONE_MB, "raised_boundary": TWO_MB,
                 "form_param_has_max_part_size": "max_part_size" in inspect.signature(Form).parameters},
        "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("20_fastapi_form.json", payload)
    for name, cell in cells.items():
        print(f"{name:32} status={cell.get('status')} field_bytes={cell.get('field_bytes')} "
              f"detail={cell.get('detail', '')!r} ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
