"""Cut-point control: the same 200 KB header in 4 KiB pieces, and in 1 KiB pieces with no pause.

The main cut-point probe (06_cut.py) sends 1 KiB pieces with a 1 ms check between them. This
control repeats the measurement with two other client shapes, seven runs per server, to show
how much the recorded cut point depends on the piece size and the checking interval.
"""
from __future__ import annotations

import json
import pathlib
import select
import socket
import statistics
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402

RUNS = 7
VALUE = 200_000
PROFILES = ["gunicorn", "aiohttp", "http_server", "uvicorn_h11", "uvicorn_httptools",
            "gunicorn_uvicorn_worker"]
CONDITIONS = [
    {"name": "4k_1ms", "label": "4 KiB chunk, 1 ms check", "chunk": 4096, "pause_ms": 1.0},
    {"name": "1k_0ms", "label": "1 KiB chunk, no pause", "chunk": 1024, "pause_ms": 0.0},
]
PREFIX = b"GET / HTTP/1.1\r\nHost: t\r\nX-Big: "


def one(port: int, chunk: int, pause: float) -> dict:
    payload = PREFIX + b"a" * VALUE + b"\r\n\r\n"
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    sent = 0
    answered_at = None
    try:
        for start in range(0, len(payload), chunk):
            piece = payload[start:start + chunk]
            try:
                sock.sendall(piece)
            except OSError:
                break
            sent += len(piece)
            ready, _, _ = select.select([sock], [], [], pause)
            if ready:
                answered_at = sent
                break
        data = b""
        try:
            while True:
                piece = sock.recv(65536)
                if not piece:
                    break
                data += piece
                if b"\r\n\r\n" in data:
                    break
        except (socket.timeout, OSError):
            pass
        parsed = common.parse_response(data)
        point = answered_at if answered_at is not None else sent
        return {"answer_point": point, "sent": sent, "request_bytes": len(payload),
                "status": parsed["status"], "early": point < len(payload)}
    finally:
        sock.close()


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    cells: dict[str, dict] = {}
    for condition in CONDITIONS:
        cells[condition["name"]] = {}
        for profile in PROFILES:
            with common.Server(profile) as server:
                runs = [one(server.port, condition["chunk"], condition["pause_ms"] / 1000.0)
                        for _ in range(RUNS)]
                points = [run["answer_point"] for run in runs]
                statuses = [run["status"] for run in runs]
                point = int(statistics.median(points))
                first = runs[0]
                cells[condition["name"]][profile] = {
                    "chunk": condition["chunk"], "pause_ms": condition["pause_ms"],
                    "runs": points, "statuses": statuses, "point": point,
                    "min": min(points), "max": max(points), "status": first["status"],
                    "early": point < first["request_bytes"],
                    "early_runs": sum(1 for run in runs if run["early"]),
                    "identical_runs": sum(1 for run in runs
                                          if (run["answer_point"], run["status"])
                                          == (first["answer_point"], first["status"])),
                }
                print(f"{condition['name']:7s} {profile:24s} point={point:7d} "
                      f"range={min(points)}-{max(points)} status={first['status']} "
                      f"runs={points}")
    record = {"meta": {"runs_each": RUNS, "value_bytes": VALUE, "profiles": len(PROFILES),
                       "conditions": CONDITIONS},
              "cells": cells}
    (RESULTS / "06_cut_control.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 06_cut_control.json")


if __name__ == "__main__":
    main()
