"""Measure aiohttp 3.14.5 request.post() and request.multipart() against client_max_size.

    python3 probes/16_post.py    # writes results/16_post.json

request.post() reads an urlencoded body through read() and checks a multipart body against
client_max_size with the bytes buffered so far (payload.total_bytes); request.multipart() with
part.read() checks each part. Each cell is repeated 5 times, with the request body sized so
the total is exactly 1,048,576 or 1,048,577 bytes (multipart overhead included).
"""
from __future__ import annotations

import http.client
import importlib.util
import json
import pathlib
import time

from common import repeat, save

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("probe03", HERE / "03_aiohttp.py")
probe03 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe03)
AiohttpServer = probe03.AiohttpServer

RUNS = 5
BOUNDARY = 1024 * 1024
SMALL = 1024
MULTIPART_BOUNDARY = "----tb92boundary"
URLENCODED_TYPE = "application/x-www-form-urlencoded"
MULTIPART_TYPE = f"multipart/form-data; boundary={MULTIPART_BOUNDARY}"


def multipart_text(value: bytes) -> bytes:
    return (f"--{MULTIPART_BOUNDARY}\r\nContent-Disposition: form-data; "
            f'name="field"\r\n\r\n'.encode() + value + f"\r\n--{MULTIPART_BOUNDARY}--\r\n".encode())


def multipart_file(value: bytes) -> bytes:
    return (f"--{MULTIPART_BOUNDARY}\r\nContent-Disposition: form-data; "
            f'name="upload"; filename="a.bin"\r\n'
            f"Content-Type: application/octet-stream\r\n\r\n".encode() + value
            + f"\r\n--{MULTIPART_BOUNDARY}--\r\n".encode())


TEXT_OVERHEAD = len(multipart_text(b""))
FILE_OVERHEAD = len(multipart_file(b""))


def post(port: int, body: bytes, content_type: str) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        conn.request("POST", "/upload", body=body, headers={"Content-Type": content_type})
        response = conn.getresponse()
        text = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(text.encode()), "body": text[:160]}
        try:
            payload = json.loads(text)
            record["received"] = payload.get("received")
            record["fields"] = payload.get("fields", payload.get("parts"))
        except Exception:                                      # noqa: BLE001
            record["received"] = None
        return record
    finally:
        conn.close()


def multipart_body(value: bytes, file_part: bool) -> bytes:
    return multipart_file(value) if file_part else multipart_text(value)


def main() -> None:
    cells: dict[str, dict] = {}
    with AiohttpServer(BOUNDARY, "post") as server:
        port = server.port
        cells["post_url_1m"] = repeat(
            lambda: post(port, b"field=" + b"x" * (BOUNDARY - 6), URLENCODED_TYPE), RUNS)
        cells["post_url_1m_plus1"] = repeat(
            lambda: post(port, b"field=" + b"x" * (BOUNDARY - 5), URLENCODED_TYPE), RUNS)
        cells["post_mp_text_1m"] = repeat(
            lambda: post(port, multipart_body(b"x" * (BOUNDARY - TEXT_OVERHEAD), False),
                         MULTIPART_TYPE), RUNS)
        cells["post_mp_text_1m_plus1"] = repeat(
            lambda: post(port, multipart_body(b"x" * (BOUNDARY + 1 - TEXT_OVERHEAD), False),
                         MULTIPART_TYPE), RUNS)
        cells["post_mp_file_1m"] = repeat(
            lambda: post(port, multipart_body(b"x" * (BOUNDARY - FILE_OVERHEAD), True),
                         MULTIPART_TYPE), RUNS)
        cells["post_mp_file_1m_plus1"] = repeat(
            lambda: post(port, multipart_body(b"x" * (BOUNDARY + 1 - FILE_OVERHEAD), True),
                         MULTIPART_TYPE), RUNS)
    with AiohttpServer(SMALL, "post") as server:
        port = server.port
        cells["post_url_1024_limit_1024"] = repeat(
            lambda: post(port, b"field=" + b"x" * (SMALL - 6), URLENCODED_TYPE), RUNS)
        cells["post_url_1025_limit_1024"] = repeat(
            lambda: post(port, b"field=" + b"x" * (SMALL - 5), URLENCODED_TYPE), RUNS)
    with AiohttpServer(BOUNDARY, "multipart_part") as server:
        port = server.port
        cells["part_text_1m"] = repeat(
            lambda: post(port, multipart_body(b"x" * BOUNDARY, False), MULTIPART_TYPE), RUNS)
        cells["part_text_1m_plus1"] = repeat(
            lambda: post(port, multipart_body(b"x" * (BOUNDARY + 1), False), MULTIPART_TYPE),
            RUNS)

    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "default_client_max_size": BOUNDARY, "small_limit": SMALL,
                 "multipart_boundary": MULTIPART_BOUNDARY,
                 "text_overhead_bytes": TEXT_OVERHEAD,
                 "file_overhead_bytes": FILE_OVERHEAD,
                 "urlencoded_prefix": "field="},
        "cells": cells,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("16_post.json", payload)
    for name, cell in cells.items():
        print(f"{name:28} status={cell.get('status')} received={cell.get('received')} "
              f"fields={cell.get('fields')} body={str(cell.get('body', ''))[:52]!r} "
              f"ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
