"""one_at_a_time() on a pool proxy: the v2 TypeError reproduced, and the fixed lock measured.

    python3 probes/16_proxy_lock.py    # writes results/16_proxy_lock.json

A PoolConnectionProxy has __slots__ = ('_con', '_holder') and no __weakref__, so the v2 body
(LOCKS[conn] = asyncio.Lock() on a WeakKeyDictionary) raises TypeError. The fixed module keeps
such locks in a plain table while a caller is inside or waiting. This probe runs both, five
times each, with five tasks sharing one acquired proxy and then five tasks sharing one
asyncpg.connect() Connection.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time
import weakref

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import asyncpg  # noqa: E402
import connbusy  # noqa: E402
import pgprobe  # noqa: E402
from common import summarise  # noqa: E402

OUT = pgprobe.RESULTS / "16_proxy_lock.json"
RUNS = 5
TASKS = 5
SLEEP_S = 0.05

LOCKS_V2: "weakref.WeakKeyDictionary[object, asyncio.Lock]" = weakref.WeakKeyDictionary()


def v2_lock_for(conn):
    """The v2 lookup: key the WeakKeyDictionary by the object the caller passed."""
    lock = LOCKS_V2.get(conn)
    if lock is None:
        lock = asyncio.Lock()
        LOCKS_V2[conn] = lock
    return lock


async def proxy_run(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        proxy = await pool.acquire()
        try:
            weakref.ref(proxy)
            weakref_error = {"class": None, "message": None}
        except TypeError as exc:
            weakref_error = {"class": type(exc).__name__, "message": str(exc)}
        try:
            v2_lock_for(proxy)
            v2_error = {"class": None, "message": None}
        except TypeError as exc:
            v2_error = {"class": type(exc).__name__, "message": str(exc)}

        async def task(index: int):
            try:
                async with connbusy.one_at_a_time(proxy):
                    value = await proxy.fetchval(
                        "SELECT $1::text FROM (SELECT pg_sleep($2)) AS s",
                        f"task-{index}", SLEEP_S)
                return {"kind": "ok", "value": value}
            except Exception as exc:                                  # noqa: BLE001
                return {"kind": type(exc).__name__, "message": str(exc)[:80]}

        started = time.perf_counter()
        results = await asyncio.gather(*[task(i) for i in range(TASKS)])
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        pinned_after = len(connbusy._PINNED)
        locks_after = len(connbusy.LOCKS)
        await pool.release(proxy)
        return {"weakref_error": weakref_error, "v2_error": v2_error,
                "ok_count": sum(1 for item in results if item["kind"] == "ok"),
                "error_count": sum(1 for item in results if item["kind"] != "ok"),
                "values": sorted(item.get("value", item["kind"]) for item in results),
                "elapsed_ms": elapsed_ms, "pinned_after": pinned_after,
                "locks_after": locks_after}
    finally:
        await pool.close()


async def connect_run(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        async def task(index: int):
            try:
                async with connbusy.one_at_a_time(conn):
                    value = await conn.fetchval(
                        "SELECT $1::text FROM (SELECT pg_sleep($2)) AS s",
                        f"task-{index}", SLEEP_S)
                return {"kind": "ok", "value": value}
            except Exception as exc:                                  # noqa: BLE001
                return {"kind": type(exc).__name__, "message": str(exc)[:80]}

        started = time.perf_counter()
        results = await asyncio.gather(*[task(i) for i in range(TASKS)])
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
        await conn.close()
        return {"ok_count": sum(1 for item in results if item["kind"] == "ok"),
                "error_count": sum(1 for item in results if item["kind"] != "ok"),
                "values": sorted(item.get("value", item["kind"]) for item in results),
                "elapsed_ms": elapsed_ms, "locks_after_close": len(connbusy.LOCKS)}
    finally:
        if not conn.is_closed():
            await conn.close()


def main() -> None:
    with pgprobe.Cluster("proxy-lock") as cluster:
        proxy_runs = [asyncio.run(proxy_run(cluster)) for _ in range(RUNS)]
        connect_runs = [asyncio.run(connect_run(cluster)) for _ in range(RUNS)]
    first = proxy_runs[0]
    weak_same = len({(run["weakref_error"]["class"], run["weakref_error"]["message"])
                     for run in proxy_runs})
    v2_same = len({(run["v2_error"]["class"], run["v2_error"]["message"]) for run in proxy_runs})
    proxy_shape = len({(run["ok_count"], run["error_count"], tuple(run["values"]),
                        run["pinned_after"]) for run in proxy_runs})
    connect_shape = len({(run["ok_count"], run["error_count"], tuple(run["values"]))
                         for run in connect_runs})
    payload = {
        "meta": {"runs": RUNS, "tasks": TASKS, "sleep_ms": int(SLEEP_S * 1000),
                 "cells": 2},
        "proxy": {
            "weakref_class": first["weakref_error"]["class"],
            "weakref_message": first["weakref_error"]["message"],
            "weakref_identical_runs": RUNS if weak_same == 1 else 0,
            "v2_class": first["v2_error"]["class"],
            "v2_message": first["v2_error"]["message"],
            "v2_identical_runs": RUNS if v2_same == 1 else 0,
            "ok_count": first["ok_count"], "error_count": first["error_count"],
            "values": first["values"],
            "elapsed_ms": summarise([run["elapsed_ms"] for run in proxy_runs], 1),
            "pinned_after": first["pinned_after"],
            "identical_runs": RUNS if proxy_shape == 1 else 0,
            "runs": RUNS,
        },
        "connect": {
            "ok_count": first["ok_count"], "error_count": first["error_count"],
            "values": connect_runs[0]["values"],
            "elapsed_ms": summarise([run["elapsed_ms"] for run in connect_runs], 1),
            "locks_after_close": connect_runs[0]["locks_after_close"],
            "identical_runs": RUNS if connect_shape == 1 else 0,
            "runs": RUNS,
        },
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(payload["proxy"], ensure_ascii=False)[:400])
    print(json.dumps(payload["connect"], ensure_ascii=False))
    print("saved results/16_proxy_lock.json")


if __name__ == "__main__":
    main()
