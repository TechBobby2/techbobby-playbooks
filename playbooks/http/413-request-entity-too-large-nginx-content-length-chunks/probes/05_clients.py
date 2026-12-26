"""Measure what clients see when nginx refuses a 2 MiB upload at default client_max_body_size.

    python3 probes/05_clients.py    # writes results/05_clients.json
"""
from __future__ import annotations

import asyncio
import http.client
import json
import subprocess
import time

from aiohttp import ClientSession

from common import Backend, Nginx, repeat, save

RUNS = 5
BOUNDARY = 1024 * 1024
TWO_MB = 2 * BOUNDARY
URL_TEMPLATE = "http://127.0.0.1:{port}/upload"
FORMAT = "%{http_code} %{size_upload} %{exitcode}"


def curl(port: int, size: int, flags: list[str]) -> dict:
    command = ["curl", "-s", "-o", "/dev/null", "-w", FORMAT, *flags, "-X", "POST",
               "--data-binary", "@-", URL_TEMPLATE.format(port=port)]
    done = subprocess.run(command, input=b"x" * size, capture_output=True, timeout=30)
    text = done.stdout.decode().strip()
    http_code, size_upload, exitcode = (text.split() + ["", "", ""])[:3]
    return {"http_code": int(http_code) if http_code.isdigit() else None,
            "size_upload": int(size_upload) if size_upload.isdigit() else 0,
            "exitcode": int(exitcode) if exitcode.lstrip("-").isdigit() else None,
            "returncode": done.returncode, "stderr": done.stderr.decode()[:120]}


def curl_fixed(port: int, size: int, flags: list[str]) -> dict:
    samples = [curl(port, size, flags) for _ in range(RUNS)]
    base = json.dumps(samples[0], sort_keys=True)
    identical = sum(1 for sample in samples if json.dumps(sample, sort_keys=True) == base)
    record = dict(samples[0])
    record["identical_runs"] = identical
    record["runs"] = RUNS
    return record


def curl_variable(port: int, size: int, flags: list[str]) -> dict:
    samples = [curl(port, size, flags) for _ in range(RUNS)]
    uploads = sorted(sample["size_upload"] for sample in samples)
    outcomes = {(sample["http_code"], sample["exitcode"]) for sample in samples}
    record = dict(samples[0])
    record.update({"size_upload_min": uploads[0], "size_upload_max": uploads[-1],
                   "size_upload_median": uploads[len(uploads) // 2],
                   "size_upload_samples": uploads,
                   "outcomes_identical": len(outcomes) == 1, "runs": RUNS})
    return record


def httpclient(port: int, size: int) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("POST", "/upload", body=b"x" * size,
                     headers={"Content-Type": "application/octet-stream"})
        response = conn.getresponse()
        body = response.read()
        return {"status": response.status, "reason": response.reason,
                "bytes": len(body), "exception": ""}
    except Exception as exc:                                   # noqa: BLE001
        return {"status": None, "reason": "", "bytes": None,
                "exception": type(exc).__name__ + ": " + str(exc)[:100]}
    finally:
        conn.close()


async def aiohttp_post(port: int, size: int) -> dict:
    async with ClientSession() as session:
        try:
            async with session.post(URL_TEMPLATE.format(port=port), data=b"x" * size) as resp:
                text = await resp.text()
                return {"status": resp.status, "reason": resp.reason,
                        "bytes": len(text.encode()), "body_title": "413 Request Entity Too Large"
                        if "Request Entity Too Large" in text else "", "exception": ""}
        except Exception as exc:                               # noqa: BLE001
            return {"status": None, "reason": "", "bytes": None,
                    "exception": type(exc).__name__ + ": " + str(exc)[:100]}


def main() -> None:
    cells: dict[str, dict] = {}
    with Backend() as backend, Nginx(backend.port) as nginx:
        port = nginx.port
        cells["curl_default_2m"] = curl_fixed(port, TWO_MB, [])
        cells["curl_no_expect_2m"] = curl_variable(port, TWO_MB, ["-H", "Expect:"])
        cells["curl_fail_2m"] = curl_fixed(port, TWO_MB, ["-f"])
        cells["curl_no_expect_fail_2m"] = curl_variable(port, TWO_MB, ["-H", "Expect:", "-f"])
        cells["curl_1m_ok"] = curl_fixed(port, BOUNDARY, [])
        cells["httpclient_2m"] = repeat(lambda: httpclient(port, TWO_MB), RUNS)
        cells["httpclient_16m"] = repeat(lambda: httpclient(port, 16 * BOUNDARY), RUNS)
        cells["aiohttp_client_2m"] = repeat(
            lambda: asyncio.run(aiohttp_post(port, TWO_MB)), RUNS)

    payload = {"meta": {"cells": len(cells), "runs_each": RUNS,
                        "variable_upload_cells": ["curl_no_expect_2m",
                                                  "curl_no_expect_fail_2m"]},
               "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save("05_clients.json", payload)
    for name, cell in cells.items():
        print(f"{name:28} http={cell.get('http_code') or cell.get('status')} "
              f"upload={cell.get('size_upload', cell.get('size_upload_samples'))} "
              f"exit={cell.get('exitcode')} exc={cell.get('exception','')!r} "
              f"runs={cell.get('runs')} ident={cell.get('identical_runs', cell.get('outcomes_identical'))}")


if __name__ == "__main__":
    main()
