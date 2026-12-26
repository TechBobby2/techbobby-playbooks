"""The four InterfaceError texts the first pass read only in the source, called for real.

    python3 probes/05_others.py    # writes results/05_others.json

Each cell makes the call the source line guards, five times, and records the class,
message, SQLSTATE and time to raise:
  pool_closing                 pool.acquire() while pool.close() waits for the held connection
  underlying_closed            a PreparedStatement fetched after its Connection was closed
  pool_initializing            a second await on a Pool whose first await is still initialising
  cursor_outside_transaction   await conn.cursor(...) outside async with conn.transaction()
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402
from common import describe, summarise  # noqa: E402

OUT = pgprobe.RESULTS / "05_others.json"
RUNS = 5
CLOSE_SETTLE_S = 0.05
INIT_HOLD_S = 0.05


def us(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1_000_000.0, 2)


async def pool_closing(cluster: "pgprobe.Cluster") -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        conn = await pool.acquire()
        closing = asyncio.create_task(pool.close())
        await asyncio.sleep(CLOSE_SETTLE_S)          # close() has set _closing and waits
        closing_while = pool.is_closing()
        started = time.perf_counter()
        try:
            await pool.acquire()
            second = {"kind": "ok", "us": us(started)}
        except Exception as exc:                                      # noqa: BLE001
            second = {"kind": "error", "us": us(started), **describe(exc)}
        await pool.release(conn)                     # the held connection goes back
        await closing
        return {"second": second, "closing_while": closing_while,
                "closed_after": pool.is_closing()}
    finally:
        if not pool.is_closing():
            await pool.close()


async def underlying_closed(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        stmt = await conn.prepare("SELECT 1")
        await conn.close()
        started = time.perf_counter()
        try:
            value = await stmt.fetch()
            second = {"kind": "ok", "us": us(started), "value": str(value)[:40]}
        except Exception as exc:                                      # noqa: BLE001
            second = {"kind": "error", "us": us(started), **describe(exc)}
        return {"resource": type(stmt).__name__, "connection_closed": conn.is_closed(),
                "second": second}
    finally:
        if not conn.is_closed():
            await conn.close()


async def pool_initializing(cluster: "pgprobe.Cluster") -> dict:
    async def slow_init(con) -> None:                # holds _initialize() until we call again
        await asyncio.sleep(INIT_HOLD_S)

    loop = asyncio.get_running_loop()
    pool = asyncpg.pool.Pool(
        cluster.uri(), init_size=1, min_size=1, max_size=1, max_queries=50000,
        max_inactive_connection_lifetime=300.0, loop=loop,
        connection_class=asyncpg.Connection, record_class=asyncpg.Record, init=slow_init)
    first = asyncio.ensure_future(pool)              # runs Pool.__await__ -> _async__init__
    await asyncio.sleep(0.01)                        # the first task is inside _initialize
    initializing_while = pool._initializing
    started = time.perf_counter()
    try:
        await pool                                    # a second await on the same Pool
        second = {"kind": "ok", "us": us(started)}
    except Exception as exc:                                      # noqa: BLE001
        second = {"kind": "error", "us": us(started), **describe(exc)}
    ready = await first
    initialized_after = pool._initialized
    await pool.close()
    return {"second": second, "initializing_while": initializing_while,
            "initialized_after": initialized_after, "same_pool": ready is pool}


async def cursor_outside_transaction(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        factory = conn.cursor("SELECT 1")
        started = time.perf_counter()
        try:
            cursor = await factory
            rows = await cursor.fetch(1)
            second = {"kind": "ok", "us": us(started), "rows": str(rows)[:40]}
        except Exception as exc:                                      # noqa: BLE001
            second = {"kind": "error", "us": us(started), **describe(exc)}
        # control: the same query through a cursor inside a transaction returns its row
        async with conn.transaction():
            cursor = await conn.cursor("SELECT 1")
            inside_rows = [row[0] for row in await cursor.fetch(1)]
        return {"factory": type(factory).__name__, "second": second,
                "inside_transaction": inside_rows}
    finally:
        await conn.close()


def summarise_cell(runs: list[dict]) -> dict:
    out = dict(runs[0])
    values = [run["second"]["us"] for run in runs if isinstance(run["second"].get("us"), (int, float))]
    out["second_us"] = summarise(values)
    shapes = {json.dumps(run, sort_keys=True, default=str) for run in runs}
    out["runs"] = RUNS
    out["identical_runs"] = RUNS if len(shapes) == 1 else len(shapes)
    return out


async def main() -> None:
    cells: dict = {}
    with pgprobe.Cluster("others") as cluster:
        plan = [
            ("pool_closing", pool_closing,
             "pool.acquire() while pool.close() waits for the held connection"),
            ("underlying_closed", underlying_closed,
             "PreparedStatement.fetch() after its Connection was closed"),
            ("pool_initializing", pool_initializing,
             "a second await on a Pool whose first await is still initialising"),
            ("cursor_outside_transaction", cursor_outside_transaction,
             "await conn.cursor('SELECT 1') outside async with conn.transaction()"),
        ]
        for name, maker, operation in plan:
            runs = [await maker(cluster) for _ in range(RUNS)]
            cell = summarise_cell(runs)
            cell["operation"] = operation
            cells[name] = cell
            second = cell["second"]
            print(f"{name}: {second.get('kind')} {second.get('class')} "
                  f"{second.get('message')!r} sqlstate={second.get('sqlstate')!r} "
                  f"us={cell['second_us']['median']} identical={cell['identical_runs']}/{RUNS}")
    payload = {"meta": {"cells": len(cells), "runs_each": RUNS,
                        "close_settle_s": CLOSE_SETTLE_S, "init_hold_s": INIT_HOLD_S},
               "cells": cells}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"saved {OUT} cells={len(cells)}")


if __name__ == "__main__":
    asyncio.run(main())
