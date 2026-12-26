"""Measure aiohttp 3.14.5 request.content streaming paths against the default client_max_size.

    python3 probes/15_stream.py    # writes results/15_stream.json

The app's handler reads the body through request.content.iter_chunked(65536), through
request.content.readany() or through request.content.read() instead of request.read().
Each cell is repeated 5 times; the read() handler cells are the reference boundary.
"""
from __future__ import annotations

import importlib.util
import pathlib
import time

from common import repeat, save

HERE = pathlib.Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("probe03", HERE / "03_aiohttp.py")
probe03 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe03)

RUNS = 5
BOUNDARY = 1024 * 1024


def record(cell: dict) -> dict:
    keep = ("status", "reason", "bytes", "received", "body", "bytes_sent_before_response",
            "total")
    return {key: cell[key] for key in keep if key in cell}


def main() -> None:
    cells: dict[str, dict] = {}
    with probe03.AiohttpServer(BOUNDARY, "read") as server:
        port = server.port
        cells["read_cl_1m_plus1"] = repeat(lambda: record(probe03.post(port, BOUNDARY + 1)), RUNS)
        cells["read_chunked_1m_plus1"] = repeat(
            lambda: record(probe03.chunked(port, BOUNDARY + 1)), RUNS)
    with probe03.AiohttpServer(BOUNDARY, "iter_chunked") as server:
        port = server.port
        cells["iter_chunked_cl_1m"] = repeat(lambda: record(probe03.post(port, BOUNDARY)), RUNS)
        cells["iter_chunked_cl_1m_plus1"] = repeat(
            lambda: record(probe03.post(port, BOUNDARY + 1)), RUNS)
        cells["iter_chunked_cl_2m"] = repeat(
            lambda: record(probe03.post(port, 2 * BOUNDARY)), RUNS)
        cells["iter_chunked_chunked_1m_plus1"] = repeat(
            lambda: record(probe03.chunked(port, BOUNDARY + 1)), RUNS)
    with probe03.AiohttpServer(BOUNDARY, "readany") as server:
        port = server.port
        cells["readany_cl_1m_plus1"] = repeat(
            lambda: record(probe03.post(port, BOUNDARY + 1)), RUNS)
        cells["readany_chunked_1m_plus1"] = repeat(
            lambda: record(probe03.chunked(port, BOUNDARY + 1)), RUNS)
    with probe03.AiohttpServer(BOUNDARY, "content_read") as server:
        port = server.port
        cells["content_read_cl_1m_plus1"] = repeat(
            lambda: record(probe03.post(port, BOUNDARY + 1)), RUNS)
    with probe03.AiohttpServer(1024, "iter_chunked") as server:
        port = server.port
        cells["iter_chunked_cl_1025_limit_1024"] = repeat(
            lambda: record(probe03.post(port, 1025)), RUNS)

    payload = {
        "meta": {"cells": len(cells), "runs_each": RUNS, "runs_total": len(cells) * RUNS,
                 "default_client_max_size": BOUNDARY, "small_limit": 1024,
                 "modes": ["read", "iter_chunked", "readany", "content_read"],
                 "iter_chunked_size": 65536},
        "cells": cells,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("15_stream.json", payload)
    for name, cell in cells.items():
        print(f"{name:34} status={cell.get('status')} received={cell.get('received')} "
              f"sent={cell.get('bytes_sent_before_response')} "
              f"body={str(cell.get('body', ''))[:52]!r} ident={cell['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
