#!/usr/bin/env python3
"""Experiment D driver: time one loop-related method, then print JSON."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
import tracemalloc
import warnings


def open_fds() -> set:
    listed = os.listdir("/proc/self/fd")
    # The listing's own directory descriptor is closed by the time listdir returns.
    return {fd for fd in listed if os.path.exists(f"/proc/self/fd/{fd}")}


async def noop() -> str:
    await asyncio.sleep(0)
    return "ok"


def measure(method: str, calls: int) -> float:
    if method == "get_event_loop":
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            loop = asyncio.get_event_loop()
        start = time.perf_counter()
        for _ in range(calls):
            asyncio.get_event_loop()
        elapsed = time.perf_counter() - start
        loop.close()
        return elapsed
    if method == "run_until_complete":
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(noop())
        start = time.perf_counter()
        for _ in range(calls):
            loop.run_until_complete(noop())
        elapsed = time.perf_counter() - start
        asyncio.set_event_loop(None)
        loop.close()
        return elapsed
    if method == "asyncio_run":
        asyncio.run(noop())
        start = time.perf_counter()
        for _ in range(calls):
            asyncio.run(noop())
        return time.perf_counter() - start
    if method == "new_event_loop_close":
        warm = asyncio.new_event_loop()
        warm.close()
        start = time.perf_counter()
        for _ in range(calls):
            loop = asyncio.new_event_loop()
            loop.close()
        return time.perf_counter() - start
    if method == "runner_new":
        with asyncio.Runner() as runner:
            runner.run(noop())
        start = time.perf_counter()
        for _ in range(calls):
            with asyncio.Runner() as runner:
                runner.run(noop())
        return time.perf_counter() - start
    if method == "runner_reuse":
        with asyncio.Runner() as runner:
            runner.run(noop())
            start = time.perf_counter()
            for _ in range(calls):
                runner.run(noop())
            return time.perf_counter() - start
    raise SystemExit(f"unknown method {method}")


def fd_kind(fd: str) -> str:
    target = os.readlink(f"/proc/self/fd/{fd}")
    if target.startswith("socket:["):
        return "socket"
    if target.startswith("anon_inode:["):
        return target[len("anon_inode:["):-1]
    return target


def resources() -> dict:
    before = open_fds()
    one = asyncio.new_event_loop()
    held = open_fds()
    new = sorted(held - before, key=int)
    fd_delta = len(new)
    kinds = sorted(fd_kind(fd) for fd in new)
    owners = []
    for attr in ("_selector", "_ssock", "_csock"):
        obj = getattr(one, attr, None)
        try:
            fileno = obj.fileno() if obj is not None else None
        except (OSError, ValueError):
            fileno = None
        owners.append({"attr": attr, "present": obj is not None,
                       "in_new": fileno is not None and str(fileno) in new})
    one.close()
    after_close = open_fds()
    tracemalloc.start()
    baseline = tracemalloc.take_snapshot()
    loops = [asyncio.new_event_loop() for _ in range(100)]
    grown = tracemalloc.take_snapshot()
    total = sum(stat.size_diff for stat in grown.compare_to(baseline, "lineno"))
    for loop in loops:
        loop.close()
    tracemalloc.stop()
    return {"fd_delta": fd_delta, "fd_restored": after_close == before,
            "fd_types": kinds, "fd_owners": owners,
            "loops": 100, "bytes_total": total, "bytes_per_loop": round(total / 100, 1)}


def main() -> None:
    method = sys.argv[1]
    if method == "resources":
        print(json.dumps(resources()))
        return
    calls = int(sys.argv[2])
    seconds = measure(method, calls)
    print(json.dumps({"method": method, "calls": calls, "wall_ms": round(seconds * 1000, 4)}))


if __name__ == "__main__":
    main()
