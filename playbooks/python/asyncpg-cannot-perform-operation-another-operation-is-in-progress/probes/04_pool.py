"""Pool behaviour around the same guard: proxies, release, and pool-level calls.

    python3 probes/04_pool.py    # writes results/04_pool.json
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import re
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402
from common import describe, summarise  # noqa: E402

OUT = pgprobe.RESULTS / "04_pool.json"
RUNS = 5
SLEEP_S = 0.2
SETTLE_S = 0.05


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 2)


def us(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1_000_000.0, 2)


def tidy(record: dict) -> dict:
    record = dict(record)
    if record.get("message"):
        record["message"] = re.sub(r"0x[0-9a-fA-F]+", "0xADDR", record["message"])
    return record


async def proxy_gather(cluster: "pgprobe.Cluster", size: int) -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=2)
    try:
        async with pool.acquire() as conn:
            async def worker(index: int) -> dict:
                started = time.perf_counter()
                try:
                    value = await conn.fetchval(
                        "SELECT $1 FROM (SELECT pg_sleep($2)) AS s", f"task-{index}", SLEEP_S)
                    return {"kind": "ok", "value": value, "ms": round(ms(started), 1)}
                except Exception as exc:                              # noqa: BLE001
                    return {"kind": "error", "us": us(started), **tidy(describe(exc))}

            results = await asyncio.gather(*[worker(i) for i in range(size)])
            after_started = time.perf_counter()
            after = await conn.fetchval("SELECT 1")
            after_ms = ms(after_started)
        return {"results": results, "after": after, "after_ms": after_ms}
    finally:
        await pool.close()


async def proxy_gather_cell(cluster: "pgprobe.Cluster", size: int) -> dict:
    runs = [await proxy_gather(cluster, size) for _ in range(RUNS)]
    errors = [item for run in runs for item in run["results"] if item["kind"] == "error"]
    ok = [item for run in runs for item in run["results"] if item["kind"] == "ok"]
    shapes = {(sum(1 for i in run["results"] if i["kind"] == "ok"),
               sum(1 for i in run["results"] if i["kind"] == "error"),
               run["after"]) for run in runs}
    return {
        "size": size,
        "ok_count": sum(1 for item in runs[0]["results"] if item["kind"] == "ok"),
        "error_count": sum(1 for item in runs[0]["results"] if item["kind"] == "error"),
        "error_class": errors[0]["class"] if errors else None,
        "error_message": errors[0]["message"] if errors else None,
        "error_sqlstate": str(errors[0]["sqlstate"]) if errors else None,
        "error_us": summarise([item["us"] for item in errors]),
        "ok_ms": summarise([item["ms"] for item in ok], 1),
        "after": runs[0]["after"],
        "runs": RUNS,
        "identical_runs": RUNS if len(shapes) == 1 else 0,
    }


async def release_while_busy(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        conn = await pool.acquire()
        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S * 2.5})"))
        await asyncio.sleep(SETTLE_S)
        started = time.perf_counter()
        try:
            await pool.release(conn)
            release = {"kind": "ok", "ms": ms(started)}
        except Exception as exc:                                      # noqa: BLE001
            release = {"kind": "error", "ms": ms(started), **tidy(describe(exc))}
        try:
            await task
            task_result = {"kind": "ok"}
        except Exception as exc:                                      # noqa: BLE001
            task_result = {"kind": "error", **tidy(describe(exc))}
        async with pool.acquire(timeout=5) as conn2:
            after = await conn2.fetchval("SELECT 1")
        return {"release": release, "task": task_result, "after": after}
    finally:
        await pool.close()


async def use_after_release(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        conn = await pool.acquire()
        await pool.release(conn)
        started = time.perf_counter()
        try:
            value = await conn.fetchval("SELECT 1")
            second = {"kind": "ok", "value": value, "us": us(started)}
        except Exception as exc:                                      # noqa: BLE001
            second = {"kind": "error", "us": us(started), **tidy(describe(exc))}
        try:
            await pool.release(conn)
            double_release = "no-error"
        except Exception as exc:                                      # noqa: BLE001
            double_release = type(exc).__name__
        return {"second": second, "double_release": double_release}
    finally:
        await pool.close()


async def exit_with_task(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        async with pool.acquire() as conn:
            async def later() -> dict:
                await asyncio.sleep(0.05)
                started = time.perf_counter()
                try:
                    value = await conn.fetchval("SELECT 1")
                    return {"kind": "ok", "value": value, "us": us(started)}
                except Exception as exc:                              # noqa: BLE001
                    return {"kind": "error", "us": us(started), **tidy(describe(exc))}

            task = asyncio.create_task(later())
        result = await task
        async with pool.acquire() as conn2:
            after = await conn2.fetchval("SELECT 1")
        return {"task": result, "after": after}
    finally:
        await pool.close()


async def wrong_pool_release(cluster: "pgprobe.Cluster") -> dict:
    p1 = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    p2 = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        conn = await p1.acquire()
        try:
            await p2.release(conn)
            release = {"kind": "ok"}
        except Exception as exc:                                      # noqa: BLE001
            release = {"kind": "error", **tidy(describe(exc, limit=400))}
        await p1.release(conn)
        return {"release": release}
    finally:
        await p1.close()
        await p2.close()


async def pool_level_gather(cluster: "pgprobe.Cluster", max_size: int) -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=max_size, max_size=max_size)
    try:
        started = time.perf_counter()
        results = await asyncio.gather(
            pool.fetchval("SELECT 'a' FROM (SELECT pg_sleep(0.15)) AS s"),
            pool.fetchval("SELECT 'b' FROM (SELECT pg_sleep(0.15)) AS s"))
        elapsed = ms(started)
        return {"max_size": max_size, "results": list(results), "elapsed_ms": elapsed}
    finally:
        await pool.close()


async def acquire_timeout(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        conn = await pool.acquire()
        started = time.perf_counter()
        try:
            await pool.acquire(timeout=0.1)
            second = {"kind": "ok", "ms": ms(started)}
        except Exception as exc:                                      # noqa: BLE001
            second = {"kind": "error", "ms": ms(started), **tidy(describe(exc))}
        await pool.release(conn)
        return {"second": second}
    finally:
        await pool.close()


async def closed_raw(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    await conn.close()
    try:
        await conn.fetchval("SELECT 1")
        return {"second": {"kind": "ok"}}
    except Exception as exc:                                          # noqa: BLE001
        return {"second": {"kind": "error", **tidy(describe(exc))}}


async def closed_pool(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    await pool.close()
    try:
        await pool.fetchval("SELECT 1")
        return {"second": {"kind": "ok"}}
    except Exception as exc:                                          # noqa: BLE001
        return {"second": {"kind": "error", **tidy(describe(exc))}}


def summarise_runs(runs: list[dict], numeric: list[tuple[str, ...]]) -> dict:
    out = json.loads(json.dumps(runs[0], ensure_ascii=False))
    for path in numeric:
        values = []
        for run in runs:
            node = run
            for key in path:
                node = node.get(key) if isinstance(node, dict) else None
            if isinstance(node, (int, float)):
                values.append(node)
        if values:
            out["_summary_" + "_".join(path)] = summarise(values, 2)
    shapes = set()
    for run in runs:
        stripped = json.loads(json.dumps(run, ensure_ascii=False))
        for path in numeric:
            node = stripped
            for key in path[:-1]:
                node = node.get(key)
            if isinstance(node, dict):
                node.pop(path[-1], None)
        shapes.add(json.dumps(stripped, sort_keys=True, default=str))
    out["runs"] = RUNS
    out["identical_non_number_fields"] = RUNS if len(shapes) == 1 else len(shapes)
    return out


async def main() -> None:
    cells: dict = {}
    with pgprobe.Cluster("pool") as cluster:
        specs = [
            ("proxy_gather2", lambda: proxy_gather_cell(cluster, 2), None),
            ("proxy_gather5", lambda: proxy_gather_cell(cluster, 5), None),
            ("release_while_busy", lambda: release_while_busy(cluster),
             [("release", "ms"), ("task", "us"), ("nonzero",)]),
            ("use_after_release", lambda: use_after_release(cluster), [("second", "us")]),
            ("exit_with_task", lambda: exit_with_task(cluster), [("task", "us")]),
            ("wrong_pool_release", lambda: wrong_pool_release(cluster), []),
            ("pool_level_default", lambda: pool_level_gather(cluster, 10),
             [("elapsed_ms",)]),
            ("pool_level_max1", lambda: pool_level_gather(cluster, 1), [("elapsed_ms",)]),
            ("acquire_timeout", lambda: acquire_timeout(cluster), [("second", "ms")]),
            ("closed_raw", lambda: closed_raw(cluster), []),
            ("closed_pool", lambda: closed_pool(cluster), []),
        ]
        for name, maker, numeric in specs:
            runs = [await maker() for _ in range(RUNS)]
            if numeric:
                cells[name] = summarise_runs(runs, numeric)
            else:
                shapes = {json.dumps(run, sort_keys=True, default=str) for run in runs}
                cell = dict(runs[0])
                cell["runs"] = RUNS
                cell["identical_runs"] = RUNS if len(shapes) == 1 else len(shapes)
                cells[name] = cell
            flat = json.dumps(cells[name], ensure_ascii=False)
            print(f"{name}: {flat[:260]}")
    payload = {"meta": {"cells": len(cells), "runs_each": RUNS, "sleep_s": SLEEP_S,
                        "settle_s": SETTLE_S},
               "cells": cells}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"saved {OUT} cells={len(cells)}")


if __name__ == "__main__":
    asyncio.run(main())
