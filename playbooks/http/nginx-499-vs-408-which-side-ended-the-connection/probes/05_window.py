"""Eight seconds of a site where some readers leave before the answer arrives.

Three clients, one slow origin, and a share of the requests abandoned on purpose. The record is
what the access log would hold at the end of the window, and what the origin did anyway.
"""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import random
import socket
import threading
import time

from closer import Edge
from measure import percentile, span, write
from origin import Origin

RUNS = 3
SECONDS = 8.0
THREADS = 3
ORIGIN_DELAY = 0.6
ABORT_SHARE = 0.35
ABORT_MIN = 0.05
ABORT_MAX = 0.50


def one_run(seed: int) -> dict:
    origin = Origin(delay=ORIGIN_DELAY, body_bytes=2000).start()
    edge = Edge(upstream=origin.address, client_header_timeout=1.0, client_body_timeout=1.0,
                keepalive_timeout=1.0, send_timeout=1.0, proxy_read_timeout=5.0).start()
    rng = random.Random(seed)
    stats = {"attempts": 0, "aborted": 0, "completed": 0}
    lock = threading.Lock()
    stop_at = time.monotonic() + SECONDS

    def worker() -> None:
        while time.monotonic() < stop_at:
            sock = socket.create_connection(("127.0.0.1", edge.port), timeout=5)
            sock.sendall(b"GET / HTTP/1.1\r\nHost: edge.test\r\n\r\n")
            leave = rng.random() < ABORT_SHARE
            with lock:
                stats["attempts"] += 1
                if leave:
                    stats["aborted"] += 1
            if leave:
                time.sleep(rng.uniform(ABORT_MIN, ABORT_MAX))
                sock.close()
                continue
            sock.settimeout(5.0)
            raw = b""
            try:
                while True:
                    chunk = sock.recv(65536)
                    if not chunk:
                        break
                    raw += chunk
                    if len(raw) > 2_100:
                        break
            except (socket.timeout, ConnectionResetError):
                pass
            with lock:
                stats["completed"] += 1
            sock.close()

    started = time.monotonic()
    threads = [threading.Thread(target=worker, daemon=True) for _ in range(THREADS)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    elapsed = round(time.monotonic() - started, 1)
    time.sleep(0.4)
    access = list(edge.access)
    statuses: dict[str, int] = {}
    for row in access:
        statuses[str(row["status"])] = statuses.get(str(row["status"]), 0) + 1
    times_499 = [row["request_time"] for row in access if row["status"] == 499]
    times_200 = [row["request_time"] for row in access if row["status"] == 200]
    counts = origin.counts()
    edge.stop()
    origin.stop()
    return {"elapsed_s": elapsed, "client": stats, "statuses": statuses,
            "lines": len(access), "origin": counts,
            "request_time_499": span(times_499, 2) if times_499 else None,
            "request_time_200": span(times_200, 2) if times_200 else None,
            "p99_200": percentile(times_200, 0.99) if times_200 else None,
            "aborted_share": round(100 * (statuses.get("499", 0) / len(access)), 1)
            if access else 0.0,
            "origin_finished_after_abort": counts["completed"] - len(times_200)}


def main() -> None:
    runs = [one_run(seed) for seed in (11, 12, 13)]
    totals = [run["lines"] for run in runs]
    aborted = [run["statuses"].get("499", 0) for run in runs]
    completed = [run["statuses"].get("200", 0) for run in runs]
    record = {
        "settings": {"seconds": SECONDS, "threads": THREADS, "origin_delay_s": ORIGIN_DELAY,
                     "abort_share": ABORT_SHARE, "abort_window_s": [ABORT_MIN, ABORT_MAX],
                     "runs": RUNS},
        "summary": {
            "lines": span(totals, 0),
            "aborted": span(aborted, 0),
            "completed": span(completed, 0),
            "share_499": span([run["aborted_share"] for run in runs], 1),
            "origin_requests": span([run["origin"]["requests"] for run in runs], 0),
            "origin_completed": span([run["origin"]["completed"] for run in runs], 0),
            "finished_after_abort": span([run["origin_finished_after_abort"] for run in runs], 0),
            "request_time_499": span([run["request_time_499"]["median"] for run in runs
                                      if run["request_time_499"]], 2),
            "request_time_200": span([run["request_time_200"]["median"] for run in runs
                                      if run["request_time_200"]], 2),
        },
        "runs": runs,
    }
    print(record["summary"])
    write("05_window", record)


if __name__ == "__main__":
    main()
