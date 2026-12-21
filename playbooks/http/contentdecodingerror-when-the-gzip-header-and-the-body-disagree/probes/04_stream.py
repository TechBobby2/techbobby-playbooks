"""Stream five of the cells through requests and httpx, 16 bytes at a time.

    python3 probes/04_stream.py     # writes results/04_stream.json

The question is where a non-streaming call hides the failure: get() reads the whole body,
so the exception surfaces inside get(); with stream=True the headers come back first and
the decoder fails on a later chunk, after some bytes have already been handed over.
"""
from __future__ import annotations

import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "04_stream.json"
sys.path.insert(0, str(HERE))

import cells  # noqa: E402
from server import WireServer  # noqa: E402

STREAM_CELLS = ("gzip_ok", "gzip_plain", "gzip_crc", "gzip_trunc_half", "gzip_trailing")
CHUNK = 16
RUNS = 5
CLIENTS = ("requests", "httpx")


def _requests(url: str) -> dict:
    import requests
    response = requests.get(url, stream=True, timeout=15)
    chunks: list[int] = []
    error = None
    try:
        for chunk in response.iter_content(CHUNK):
            chunks.append(len(chunk))
    except Exception as exc:                                          # noqa: BLE001
        error = exc
    finally:
        response.close()
    return _result(response.status_code, chunks, error)


def _httpx(url: str) -> dict:
    import httpx
    chunks: list[int] = []
    error = None
    status = None
    try:
        with httpx.stream("GET", url, timeout=15) as response:
            status = response.status_code
            for chunk in response.iter_bytes(CHUNK):
                chunks.append(len(chunk))
    except Exception as exc:                                          # noqa: BLE001
        error = exc
    return _result(status, chunks, error)


def _result(status, chunks: list[int], error) -> dict:
    return {
        "status": status,
        "chunks": len(chunks),
        "bytes": sum(chunks),
        "chunk_sizes": chunks,
        "completed": error is None,
        "error_type": type(error).__name__ if error is not None else "",
        "error_class": (f"{type(error).__module__}.{type(error).__name__}"
                        if error is not None else ""),
        "error_message": " ".join(str(error).split())[:300] if error is not None else "",
    }


def main() -> None:
    specs = cells.build()
    wire = WireServer({name: specs[name] for name in STREAM_CELLS})
    port = wire.start()
    base = f"http://127.0.0.1:{port}/c/"
    fetchers = {"requests": _requests, "httpx": _httpx}
    record: dict = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "chunk_bytes": CHUNK, "runs": RUNS,
        "cells": {},
    }
    try:
        for name in STREAM_CELLS:
            entry = {}
            for client in CLIENTS:
                runs = [fetchers[client](f"{base}{client}/{name}") for _ in range(RUNS)]
                first = runs[0]
                key = ("status", "chunks", "bytes", "completed", "error_type", "error_message")
                identical = all(tuple(run[k] for k in key) == tuple(first[k] for k in key)
                                for run in runs)
                entry[client] = {**first, "identical_runs": identical,
                                 "runs": [{k: run[k] for k in key} for run in runs]}
            record["cells"][name] = entry
    finally:
        wire.stop()
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name in STREAM_CELLS:
        for client in CLIENTS:
            row = record["cells"][name][client]
            print(f"{name:16} {client:9} status={row['status']} chunks={row['chunks']:2} "
                  f"bytes={row['bytes']:3} completed={row['completed']} "
                  f"err={row['error_type']} identical={row['identical_runs']}")


if __name__ == "__main__":
    main()
