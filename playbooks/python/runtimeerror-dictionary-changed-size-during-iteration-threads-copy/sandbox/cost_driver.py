"""Time six ways of walking every key and value of a dict of N string keys, five reps each."""
from __future__ import annotations

import json
import statistics
import sys
import threading
import time

REPS = 5
METHODS = ["items_loop", "list_keys_lookup", "list_items", "copy_items", "lock_items",
           "lock_copy_iter"]


def run(method: str, d: dict, lock: threading.Lock) -> int:
    total = 0
    if method == "items_loop":
        for _k, v in d.items():
            total += v
    elif method == "list_keys_lookup":
        for k in list(d):
            total += d[k]
    elif method == "list_items":
        for _k, v in list(d.items()):
            total += v
    elif method == "copy_items":
        for _k, v in d.copy().items():
            total += v
    elif method == "lock_items":
        with lock:
            for _k, v in d.items():
                total += v
    elif method == "lock_copy_iter":
        with lock:
            snapshot = d.copy()
        for _k, v in snapshot.items():
            total += v
    else:
        raise SystemExit(f"unknown method {method}")
    return total


def main() -> None:
    n = int(sys.argv[1])
    d = {f"k{i:07d}": i for i in range(n)}
    lock = threading.Lock()
    out = {"n": n, "reps": REPS, "methods": {}}
    for method in METHODS:
        run(method, d, lock)                                    # warm-up, not recorded
        times = []
        totals = set()
        for _ in range(REPS):
            began = time.perf_counter_ns()
            total = run(method, d, lock)
            elapsed_ms = (time.perf_counter_ns() - began) / 1_000_000
            times.append(round(elapsed_ms, 3))
            totals.add(total)
        out["methods"][method] = {
            "times_ms": times,
            "median_ms": round(statistics.median(times), 3),
            "min_ms": min(times), "max_ms": max(times),
            "totals": sorted(totals),
        }
    print(json.dumps(out))


if __name__ == "__main__":
    main()
