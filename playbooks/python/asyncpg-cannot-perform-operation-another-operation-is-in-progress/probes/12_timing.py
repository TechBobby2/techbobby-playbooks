"""Time a round trip, the failing concurrent call, the pool's fetchval and the module's calls.

    python3 probes/12_timing.py    # writes results/12_timing.json
"""
from __future__ import annotations

import asyncio
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(SANDBOX))

import asyncpg  # noqa: E402
import connbusy  # noqa: E402
import pgprobe  # noqa: E402
from common import save  # noqa: E402

SESSIONS = 5
ROUNDS = 9
BUSY_SLEEP_S = 0.01
BUSY_SETTLE_S = 0.002
TEXT = "cannot perform operation: another operation is in progress"


async def measure_async(fn, calls: int) -> float:
    samples = []
    for _ in range(calls):
        started = time.perf_counter_ns()
        await fn()
        samples.append((time.perf_counter_ns() - started) / 1000.0)
    return statistics.median(samples)


def measure_sync(fn, calls: int) -> float:
    samples = []
    for _ in range(calls):
        started = time.perf_counter_ns()
        fn()
        samples.append((time.perf_counter_ns() - started) / 1000.0)
    return statistics.median(samples)


def summarize(fn, calls: int, async_cell: bool) -> dict:
    rounds = []
    session_medians = []
    for _session in range(SESSIONS):
        session_rounds = []
        for _round in range(ROUNDS):
            if async_cell:
                value = asyncio.run(measure_async(fn, calls))
            else:
                value = measure_sync(fn, calls)
            session_rounds.append(value)
        session_medians.append(statistics.median(session_rounds))
        rounds.extend(session_rounds)
    median = statistics.median(rounds)
    return {"median_us": median, "min_us": min(rounds), "max_us": max(rounds),
            "session_low_us": min(session_medians), "session_high_us": max(session_medians),
            "calls_per_round": calls, "rounds": len(rounds),
            "calls_per_s": int(round(1_000_000 / median)) if median > 0 else 0}


def main() -> None:
    dsn_holder: dict[str, str] = {}
    with pgprobe.Cluster("timing") as cluster:
        dsn_holder["dsn"] = cluster.uri()

        # The network cells open one connection per round, do ``calls`` measurements,
        # and close it; the module cells run in process with one exception object.
        async def select1(calls: int) -> float:
            conn = await asyncpg.connect(dsn_holder["dsn"])
            try:
                return await measure_async(
                    lambda: conn.fetchval("SELECT 1"), calls)
            finally:
                await conn.close()

        async def busy_error(calls: int) -> float:
            conn = await asyncpg.connect(dsn_holder["dsn"])
            try:
                samples = []

                for _ in range(calls):
                    task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({BUSY_SLEEP_S})"))
                    await asyncio.sleep(BUSY_SETTLE_S)
                    started = time.perf_counter_ns()
                    try:
                        await conn.fetchval("SELECT 1")
                    except asyncpg.InterfaceError:
                        pass
                    samples.append((time.perf_counter_ns() - started) / 1000.0)
                    await task
                return statistics.median(samples)
            finally:
                await conn.close()

        async def pool_select1(calls: int) -> float:
            pool = await asyncpg.create_pool(dsn_holder["dsn"], min_size=1, max_size=1)
            try:
                return await measure_async(lambda: pool.fetchval("SELECT 1"), calls)
            finally:
                await pool.close()

        async def lock_cell(calls: int) -> float:
            conn = await asyncpg.connect(dsn_holder["dsn"])
            try:
                async def one() -> None:
                    async with connbusy.one_at_a_time(conn):
                        pass
                return await measure_async(one, calls)
            finally:
                await conn.close()

        def summarize_rounds(round_values: list[float], calls: int) -> dict:
            sessions = [statistics.median(round_values[i * ROUNDS:(i + 1) * ROUNDS])
                        for i in range(SESSIONS)]
            median = statistics.median(round_values)
            return {"median_us": median, "min_us": min(round_values),
                    "max_us": max(round_values), "session_low_us": min(sessions),
                    "session_high_us": max(sessions), "calls_per_round": calls,
                    "rounds": len(round_values),
                    "calls_per_s": int(round(1_000_000 / median)) if median > 0 else 0}

        calls = {"select1_us": 30, "busy_error_us": 5, "pool_select1_us": 30, "lock_us": 2000,
                 "classify_us": 5000, "explain_us": 5000}
        cells: dict[str, dict] = {}
        for name, factory in (("select1_us", select1), ("busy_error_us", busy_error),
                              ("pool_select1_us", pool_select1), ("lock_us", lock_cell)):
            values = [asyncio.run(factory(calls[name])) for _ in range(SESSIONS * ROUNDS)]
            cells[name] = summarize_rounds(values, calls[name])
            print(name, cells[name])
        exc = asyncpg.InterfaceError(TEXT)
        cells["classify_us"] = summarize(lambda: connbusy.classify(TEXT), calls["classify_us"],
                                         False)
        cells["explain_us"] = summarize(lambda: connbusy.explain(exc), calls["explain_us"], False)
        for name in ("classify_us", "explain_us"):
            print(name, cells[name])

    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "rounds_each": ROUNDS,
                        "runs_total": len(cells) * SESSIONS * ROUNDS,
                        "busy_sleep_s": BUSY_SLEEP_S, "busy_settle_s": BUSY_SETTLE_S},
               "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save("12_timing.json", payload)
    for name, cell in cells.items():
        print(f"{name:20} median={cell['median_us']:.3f} us min={cell['min_us']:.3f} "
              f"max={cell['max_us']:.3f} session={cell['session_low_us']:.3f}-"
              f"{cell['session_high_us']:.3f} calls/s={cell['calls_per_s']}")


if __name__ == "__main__":
    main()
