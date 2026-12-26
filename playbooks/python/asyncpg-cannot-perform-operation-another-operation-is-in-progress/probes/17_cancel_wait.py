"""Where the wait for a cancelled query lands: on await task, or on the next query.

    python3 probes/17_cancel_wait.py    # writes results/17_cancel_wait.json

Cancel a running SELECT pg_sleep(1) after 0.05 s, await the task, then time the next two
SELECT 1 calls on the same Connection and read Protocol._is_cancelling() at each step. Also
the variant that yields 1 ms instead of awaiting the task. 5 sessions x 5 runs.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402
from common import summarise  # noqa: E402

OUT = pgprobe.RESULTS / "17_cancel_wait.json"
SESSIONS = 5
RUNS = 5
SLEEP_S = 1.0
CANCEL_AFTER_S = 0.05
WARM_SELECTS = 20


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 3)


def us(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1_000_000.0, 2)


async def one_run(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        await conn.fetchval("SELECT 1")
        samples = []
        for _ in range(WARM_SELECTS):
            started = time.perf_counter()
            await conn.fetchval("SELECT 1")
            samples.append(us(started))
        baseline_us = round(statistics.median(samples), 2)

        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
        await asyncio.sleep(CANCEL_AFTER_S)
        started = time.perf_counter()
        task.cancel()
        try:
            await task
            cancelled = "no-exception"
        except asyncio.CancelledError:
            cancelled = "CancelledError"
        await_ms = ms(started)
        cancelling_after_await = conn._protocol._is_cancelling()

        started = time.perf_counter()
        first_value = await conn.fetchval("SELECT 1")
        first_next_ms = ms(started)
        cancelling_after_next = conn._protocol._is_cancelling()

        started = time.perf_counter()
        second_value = await conn.fetchval("SELECT 1")
        second_next_us = us(started)

        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
        await asyncio.sleep(CANCEL_AFTER_S)
        task.cancel()
        await asyncio.sleep(0.001)
        cancelling_after_yield = conn._protocol._is_cancelling()
        started = time.perf_counter()
        yield_value = await conn.fetchval("SELECT 1")
        yield_next_ms = ms(started)
        try:
            await task
            yield_cancelled = "no-exception"
        except asyncio.CancelledError:
            yield_cancelled = "CancelledError"
        return {"cancelled": cancelled, "baseline_us": baseline_us, "await_ms": await_ms,
                "cancelling_after_await": cancelling_after_await,
                "first_value": first_value, "first_next_ms": first_next_ms,
                "cancelling_after_next": cancelling_after_next,
                "second_value": second_value, "second_next_us": second_next_us,
                "cancelling_after_yield": cancelling_after_yield,
                "yield_value": yield_value, "yield_next_ms": yield_next_ms,
                "yield_cancelled": yield_cancelled}
    finally:
        await conn.close()


def main() -> None:
    runs: list[dict] = []
    with pgprobe.Cluster("cancel-wait") as cluster:
        for session in range(SESSIONS):
            for _ in range(RUNS):
                runs.append(asyncio.run(one_run(cluster)))
            print(f"session {session + 1}: {len(runs)} runs")
    first = runs[0]
    payload = {
        "meta": {"sessions": SESSIONS, "runs_each": RUNS, "runs_total": len(runs),
                 "sleep_s": SLEEP_S, "cancel_after_s": CANCEL_AFTER_S,
                 "warm_selects": WARM_SELECTS,
                 "yield_s": 0.001},
        "cells": {
            "baseline_us": {**summarise([run["baseline_us"] for run in runs]),
                            "unit": "us"},
            "await_ms": {**summarise([run["await_ms"] for run in runs]),
                         "unit": "ms"},
            "first_next_ms": {**summarise([run["first_next_ms"] for run in runs]),
                              "unit": "ms"},
            "second_next_us": {**summarise([run["second_next_us"] for run in runs]),
                               "unit": "us"},
            "yield_next_ms": {**summarise([run["yield_next_ms"] for run in runs]),
                              "unit": "ms"},
        },
        "flags": {
            "cancelled": first["cancelled"],
            "cancelling_after_await_true": sum(1 for run in runs
                                               if run["cancelling_after_await"]),
            "cancelling_after_next_false": sum(1 for run in runs
                                               if not run["cancelling_after_next"]),
            "cancelling_after_yield_true": sum(1 for run in runs
                                               if run["cancelling_after_yield"]),
            "yield_cancelled": first["yield_cancelled"],
            "first_value": first["first_value"], "second_value": first["second_value"],
            "yield_value": first["yield_value"],
            "runs": len(runs),
        },
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(payload["cells"], indent=1))
    print(json.dumps(payload["flags"]))
    print("saved results/17_cancel_wait.json")


if __name__ == "__main__":
    main()
