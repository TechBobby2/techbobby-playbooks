"""The pool curve: one pool of P connections serving 24 tasks, and what happens past the wall.

Cluster: max_connections=16, superuser_reserved_connections=2, so an application role has 14
slots. Each task waits for a pooled connection, runs pg_sleep(0.02), and releases it. Five runs
per pool size. A second case lets four pools each ask for four connections, which is the same
16 slots reached from four independent pools instead of one.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "03_poolcurve.json"
RUNS = 5
MAX_CONNECTIONS = 16
SUPERUSER_RESERVED = 2
TASKS = 24
QUERY_SLEEP_S = 0.02
POOL_SIZES = [2, 4, 8, 12, 16]


def describe(exc: BaseException) -> dict:
    return {"class": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
            "message": str(exc).strip().splitlines()[0] if str(exc).strip() else ""}


async def one_pool_run(dsn: str, pool_size: int) -> dict:
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=pool_size, timeout=10)
    waits: list[float] = []
    queries: list[float] = []
    totals: list[float] = []
    failures: list[dict] = []

    async def task(index: int) -> None:
        started = time.perf_counter()
        try:
            async with pool.acquire(timeout=5) as conn:
                acquired = time.perf_counter()
                await conn.fetchval("SELECT pg_sleep($1)", QUERY_SLEEP_S)
                finished = time.perf_counter()
            waits.append((acquired - started) * 1000.0)
            queries.append((finished - acquired) * 1000.0)
            totals.append((finished - started) * 1000.0)
        except Exception as exc:  # noqa: BLE001 - failures are the measurement
            failures.append({"task": index, **describe(exc),
                             "ms": round((time.perf_counter() - started) * 1000.0, 2)})

    started = time.perf_counter()
    await asyncio.gather(*(task(i) for i in range(TASKS)))
    makespan = (time.perf_counter() - started) * 1000.0
    peak = pool.get_size()
    await pool.close()
    return {"pool_size": pool_size, "tasks": TASKS, "ok": TASKS - len(failures),
            "failures": failures, "wait_ms": waits, "query_ms": queries, "total_ms": totals,
            "makespan_ms": makespan, "pool_peak": peak}


def summarise_run(run: dict) -> dict:
    return {
        "ok": run["ok"], "failures": len(run["failures"]),
        "failure_classes": sorted({item["class"] for item in run["failures"]}),
        "failure_sqlstates": sorted({str(item["sqlstate"]) for item in run["failures"]}),
        "failure_messages": sorted({item["message"] for item in run["failures"]}),
        "wait_ms": pgprobe.summarise(run["wait_ms"]) if run["wait_ms"] else None,
        "query_ms": pgprobe.summarise(run["query_ms"]) if run["query_ms"] else None,
        "total_ms": pgprobe.summarise(run["total_ms"]) if run["total_ms"] else None,
        "makespan_ms": pgprobe.summarise([run["makespan_ms"]]),
        "pool_peak": run["pool_peak"],
    }


async def four_pools_run(dsn: str) -> dict:
    """Four independent pools of four against 14 application slots."""
    pools = [await asyncpg.create_pool(dsn, min_size=1, max_size=4, timeout=10)
             for _ in range(4)]
    failures: list[dict] = []
    acquired_total = 0

    async def task(pool_index: int, slot: int) -> None:
        nonlocal acquired_total
        pool = pools[pool_index]
        try:
            async with pool.acquire(timeout=5) as conn:
                acquired_total += 1
                await conn.fetchval("SELECT pg_sleep($1)", 0.05)
        except Exception as exc:  # noqa: BLE001
            failures.append({"pool": pool_index, "slot": slot, **describe(exc)})

    await asyncio.gather(*(task(p, s) for p in range(4) for s in range(4)))
    peaks = [pool.get_size() for pool in pools]
    for pool in pools:
        await pool.close()
    return {"tasks": 16, "kept": acquired_total, "failed": len(failures),
            "failure_classes": sorted({item["class"] for item in failures}),
            "failure_sqlstates": sorted({str(item["sqlstate"]) for item in failures}),
            "failure_messages": sorted({item["message"] for item in failures}),
            "pool_peaks": peaks, "connections": sum(peaks)}


async def main() -> None:
    settings = {"max_connections": MAX_CONNECTIONS,
                "superuser_reserved_connections": SUPERUSER_RESERVED,
                "reserved_connections": 0}
    with pgprobe.Cluster("poolcurve", settings) as cluster:
        cluster.psql("CREATE ROLE app LOGIN")
        cluster.psql("CREATE DATABASE appdb OWNER app")
        dsn = cluster.uri(user="app", database="appdb")
        config = {"max_connections": int(cluster.psql("SHOW max_connections")),
                  "superuser_reserved_connections": int(
                      cluster.psql("SHOW superuser_reserved_connections")),
                  "reserved_connections": int(cluster.psql("SHOW reserved_connections"))}
        await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)

        cells = {}
        for pool_size in POOL_SIZES:
            runs = []
            for _ in range(RUNS):
                runs.append(await one_pool_run(dsn, pool_size))
                await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
            summaries = [summarise_run(run) for run in runs]
            pooled_wait = [value for run in runs for value in run["wait_ms"]]
            pooled_query = [value for run in runs for value in run["query_ms"]]
            pooled_total = [value for run in runs for value in run["total_ms"]]
            cells[str(pool_size)] = {
                "pool_size": pool_size,
                "runs": runs,
                "ok": pgprobe.summarise([s["ok"] for s in summaries]),
                "failures": pgprobe.summarise([s["failures"] for s in summaries]),
                "failure_classes": summaries[0]["failure_classes"],
                "failure_sqlstates": summaries[0]["failure_sqlstates"],
                "failure_messages": summaries[0]["failure_messages"],
                "wait_ms": pgprobe.summarise(pooled_wait) if pooled_wait else None,
                "query_ms": pgprobe.summarise(pooled_query) if pooled_query else None,
                "total_ms": pgprobe.summarise(pooled_total) if pooled_total else None,
                "makespan_ms": pgprobe.summarise([run["makespan_ms"] for run in runs]),
                "pool_peak": pgprobe.summarise([s["pool_peak"] for s in summaries]),
                "stable": len({json.dumps([s["ok"], s["failures"]]) for s in summaries}) == 1,
            }
            print(f"pool={pool_size}: ok={cells[str(pool_size)]['ok']} "
                  f"wait={cells[str(pool_size)]['wait_ms']} "
                  f"fail={cells[str(pool_size)]['failures']}")

        four_runs = []
        for _ in range(RUNS):
            four_runs.append(await four_pools_run(dsn))
            await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
        four = {
            "runs_each": RUNS,
            "config": 4,
            "runs": four_runs,
            "kept": pgprobe.summarise([r["kept"] for r in four_runs]),
            "failed": pgprobe.summarise([r["failed"] for r in four_runs]),
            "connections": pgprobe.summarise([r["connections"] for r in four_runs]),
            "failure_classes": sorted({c for r in four_runs for c in r["failure_classes"]}),
            "failure_sqlstates": sorted({c for r in four_runs for c in r["failure_sqlstates"]}),
            "failure_messages": sorted({c for r in four_runs for c in r["failure_messages"]}),
            "stable": len({json.dumps([r["kept"], r["failed"]]) for r in four_runs}) == 1,
        }
        print("four pools:", json.dumps({k: four[k] for k in
                                          ("kept", "failed", "connections", "failure_messages")},
                                         ensure_ascii=False))

        payload = {"config": config, "tasks": TASKS, "query_sleep_s": QUERY_SLEEP_S,
                   "runs_each": RUNS, "pool_sizes": POOL_SIZES, "cells": cells,
                   "four_pools": four}
        pgprobe.write_result("03_poolcurve.json", payload)


if __name__ == "__main__":
    asyncio.run(main())
