"""uvicorn --http h11 single-write race: a longer run, the endpoints, and a split-write control.

03_h11.py tested six single-write sizes seven times each and found 98,918 bytes accepted in
4 of 7 runs. This follow-up repeats that size 40 times, repeats the accepted and refused
endpoints 20 times each, and sends the same request in two writes with a pause to measure the
receive boundary that decides the outcome (16,384 bytes of incomplete event).
"""
from __future__ import annotations

import collections
import json
import pathlib
import socket
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402

SIZE_TARGET = 98_304
RUNS = 40
ENDPOINT_TARGETS = (65_536, 131_072)
ENDPOINT_RUNS = 20
SPLIT_FIRST = (8192, 16384, 16385, 20480)
SPLIT_RUNS = 7
SPLIT_PAUSE_MS = 5.0


def single_write(port: int, payload: bytes) -> dict:
    """One sendall, then time how long the response takes after the send call returns."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    start = time.perf_counter()
    try:
        sock.sendall(payload)
    except OSError:
        pass
    sent = time.perf_counter()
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
    answered = time.perf_counter()
    sock.close()
    return {"status": common.parse_response(data)["status"],
            "send_ms": round((sent - start) * 1000, 3),
            "response_ms": round((answered - sent) * 1000, 3)}


def split_write(port: int, payload: bytes, first: int, pause_ms: float) -> int | None:
    """Send `first` bytes, pause, then the rest in one send; return the response status."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.settimeout(5)
    try:
        sock.sendall(payload[:first])
        time.sleep(pause_ms / 1000.0)
        try:
            sock.sendall(payload[first:])
        except OSError:
            pass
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
        return common.parse_response(data)["status"]
    finally:
        sock.close()


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    payload = common.raw_total(SIZE_TARGET)
    with common.Server("uvicorn_h11") as server:
        port = server.port
        runs = [single_write(port, payload) for _ in range(RUNS)]
        statuses = [run["status"] for run in runs]
        accepted = [run for run in runs if run["status"] == 200]
        rejected = [run for run in runs if run["status"] == 400]
        single = {
            "bytes": len(payload), "runs_total": RUNS, "runs": statuses,
            "accepted_runs": len(accepted), "rejected_runs": len(rejected),
            "accepted_response_ms_median":
                round(statistics.median(r["response_ms"] for r in accepted), 2)
                if accepted else None,
            "rejected_response_ms_median":
                round(statistics.median(r["response_ms"] for r in rejected), 2)
                if rejected else None,
            "accepted_send_ms_median":
                round(statistics.median(r["send_ms"] for r in accepted), 3)
                if accepted else None,
            "rejected_send_ms_median":
                round(statistics.median(r["send_ms"] for r in rejected), 3)
                if rejected else None,
        }
        print(f"single {len(payload)} bytes accepted {len(accepted)}/{RUNS} "
              f"response medians: accepted {single['accepted_response_ms_median']} ms, "
              f"rejected {single['rejected_response_ms_median']} ms")

        endpoints = {}
        for target in ENDPOINT_TARGETS:
            endpoint_payload = common.raw_total(target)
            endpoint_runs = [single_write(port, endpoint_payload)["status"]
                             for _ in range(ENDPOINT_RUNS)]
            endpoints[str(len(endpoint_payload))] = {
                "bytes": len(endpoint_payload), "runs": endpoint_runs,
                "accepted_runs": endpoint_runs.count(200),
                "rejected_runs": endpoint_runs.count(400),
            }
            print(f"endpoint {len(endpoint_payload)} bytes accepted "
                  f"{endpoint_runs.count(200)}/{ENDPOINT_RUNS}")

        split = {}
        for first in SPLIT_FIRST:
            statuses = [split_write(port, payload, first, SPLIT_PAUSE_MS)
                        for _ in range(SPLIT_RUNS)]
            counts = collections.Counter(statuses)
            split[str(first)] = {
                "first_bytes": first, "pause_ms": SPLIT_PAUSE_MS, "runs": statuses,
                "accepted_runs": counts.get(200, 0), "rejected_runs": counts.get(400, 0),
            }
            print(f"split first={first:5d} -> {statuses}")
    record = {"meta": {"size_bytes": len(payload), "runs": RUNS,
                       "endpoint_runs": ENDPOINT_RUNS, "split_runs": SPLIT_RUNS,
                       "split_pause_ms": SPLIT_PAUSE_MS},
              "single": single, "endpoints": endpoints, "split": split}
    (RESULTS / "03b_h11_race.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote 03b_h11_race.json")


if __name__ == "__main__":
    main()
