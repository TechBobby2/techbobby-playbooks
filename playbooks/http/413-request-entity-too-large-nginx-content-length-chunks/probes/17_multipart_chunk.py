"""Measure aiohttp 3.14.5 request.multipart() with a part.read_chunk() loop.

    python3 probes/17_multipart_chunk.py    # writes results/17_multipart_chunk.json

BodyPartReader.read() loops over read_chunk() and compares the accumulated part size with
client_max_size; read_chunk() itself returns the next chunk with no size comparison. This
probe drives a handler that reads every part through read_chunk(65536) only, with a multipart
text part of 1,048,576, 1,048,577 and 2,097,152 bytes at the default 1 MiB client_max_size.
Each cell is repeated 5 times.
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
TWO_MB = 2 * BOUNDARY
MULTIPART_BOUNDARY = "----tb92boundary"
MULTIPART_TYPE = f"multipart/form-data; boundary={MULTIPART_BOUNDARY}"


def multipart_text(value: bytes) -> bytes:
    return (f"--{MULTIPART_BOUNDARY}\r\nContent-Disposition: form-data; "
            f'name="field"\r\n\r\n'.encode() + value + f"\r\n--{MULTIPART_BOUNDARY}--\r\n".encode())


TEXT_OVERHEAD = len(multipart_text(b""))


def post(port: int, body: bytes, content_type: str) -> dict:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    try:
        conn.request("POST", "/upload", body=body, headers={"Content-Type": content_type})
        response = conn.getresponse()
        text = response.read().decode("utf-8", "replace")
        record = {"status": response.status, "reason": response.reason,
                  "bytes": len(text.encode()), "body": text[:160]}
        try:
            payload = json.loads(text)
            record["received"] = payload.get("received")
            record["parts"] = payload.get("parts")
        except Exception:                                      # noqa: BLE001
            record["received"] = None
            record["parts"] = None
        return record
    finally:
        conn.close()


def main() -> None:
    cells: dict[str, dict] = {}
    with AiohttpServer(BOUNDARY, "multipart_chunk") as server:
        port = server.port
        cells["part_chunk_1m"] = repeat(
            lambda: post(port, multipart_text(b"x" * BOUNDARY), MULTIPART_TYPE), RUNS)
        cells["part_chunk_1m_plus1"] = repeat(
            lambda: post(port, multipart_text(b"x" * (BOUNDARY + 1)), MULTIPART_TYPE), RUNS)
        cells["part_chunk_2m"] = repeat(
            lambda: post(port, multipart_text(b"x" * TWO_MB), MULTIPART_TYPE), RUNS)

    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "default_client_max_size": BOUNDARY, "multipart_boundary": MULTIPART_BOUNDARY,
                 "text_overhead_bytes": TEXT_OVERHEAD, "chunk_size": 65536,
                 "handler": "request.multipart() -> part.read_chunk(65536) loop"},
        "cells": cells,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("17_multipart_chunk.json", payload)
    for name, cell in cells.items():
        print(f"{name:22} status={cell.get('status')} received={cell.get('received')} "
              f"parts={cell.get('parts')} body={str(cell.get('body', ''))[:52]!r} "
              f"ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
