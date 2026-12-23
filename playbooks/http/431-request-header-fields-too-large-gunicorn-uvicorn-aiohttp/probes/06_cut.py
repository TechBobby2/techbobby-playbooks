"""How much of a 200 KB header each server reads before it answers (1 KiB chunks, 1 ms apart)."""
from __future__ import annotations

import json
import pathlib
import select
import socket
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402

RUNS = 7
VALUE = 200_000
CHUNK = 1024
PROFILES = ["gunicorn", "aiohttp", "http_server", "uvicorn_h11", "uvicorn_httptools",
            "gunicorn_uvicorn_worker"]
PREFIX = b"GET / HTTP/1.1\r\nHost: t\r\nX-Big: "


def one(port: int) -> dict:
    payload = PREFIX + b"a" * VALUE + b"\r\n\r\n"
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    sent = 0
    answered_at = None
    try:
        for start in range(0, len(payload), CHUNK):
            piece = payload[start:start + CHUNK]
            try:
                sock.sendall(piece)
            except OSError:
                break
            sent += len(piece)
            ready, _, _ = select.select([sock], [], [], 0.001)
            if ready:
                answered_at = sent
                break
        data = b""
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                data += chunk
                if b"\r\n\r\n" in data:
                    break
        except (socket.timeout, OSError):
            pass
        parsed = common.parse_response(data)
        point = answered_at if answered_at is not None else sent
        return {"answered_at": answered_at, "answer_point": point, "sent": sent,
                "request_bytes": len(payload), "status": parsed["status"],
                "early": point < len(payload)}
    finally:
        sock.close()


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells = {}
    for profile in PROFILES:
        with common.Server(profile) as server:
            runs = [one(server.port) for _ in range(RUNS)]
            first = runs[0]
            key = lambda r: (r["answer_point"], r["status"])
            cells[profile] = {**first,
                              "answered_values": [r["answer_point"] for r in runs],
                              "statuses": [r["status"] for r in runs],
                              "identical_runs": sum(1 for r in runs if key(r) == key(first))}
            print(f"{profile:24s} answer_point={first['answer_point']} sent={first['sent']} "
                  f"status={first['status']} early={first['early']} "
                  f"values={[r['answer_point'] for r in runs]}")
    record = {"meta": {"runs_each": RUNS, "value_bytes": VALUE, "chunk": CHUNK,
                       "profiles": len(PROFILES)}, "cells": cells}
    (RESULTS / "06_cut.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 06_cut.json")


if __name__ == "__main__":
    main()
