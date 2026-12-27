"""Time the module calls and six cancel operations: 10 cells x 5 sessions x 9 rounds.

    python3 probes/12_timing.py    # writes results/12_timing.json (reference only)
"""
from __future__ import annotations

import asyncio
import sys
import time

from common import ROOT, save, summarise

SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import cancelscope  # noqa: E402

CANCELLED = "asyncio.exceptions.CancelledError"
STATE = {"cancelled": False, "cancelling": 1, "returned": True}
EXAMPLE = cancelscope.from_text(CANCELLED)


async def cancel_sleep() -> None:
    task = asyncio.create_task(asyncio.sleep(10))
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def cancel_event() -> None:
    task = asyncio.create_task(asyncio.Event().wait())
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


async def timeout_zero() -> None:
    try:
        async with asyncio.timeout(0):
            await asyncio.sleep(10)
    except TimeoutError:
        pass


async def wait_for_zero() -> None:
    try:
        await asyncio.wait_for(asyncio.sleep(10), 0)
    except TimeoutError:
        pass


async def shield_cancel() -> None:
    inner = asyncio.create_task(asyncio.sleep(10))

    async def outer():
        await asyncio.shield(inner)

    task = asyncio.create_task(outer())
    await asyncio.sleep(0)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    inner.cancel()
    try:
        await inner
    except asyncio.CancelledError:
        pass


async def taskgroup_fail() -> None:
    async def boom():
        await asyncio.sleep(0)
        raise ValueError("boom")

    async def quiet():
        await asyncio.sleep(10)

    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(boom())
            group.create_task(quiet())
    except ExceptionGroup:
        pass


SYNC_CELLS = [
    ("explain_us", "cancelscope.explain()", lambda: cancelscope.explain(EXAMPLE, STATE)),
    ("gate_us", "cancelscope.gate()", lambda: cancelscope.gate(EXAMPLE, STATE)),
    ("from_text_us", "cancelscope.from_text()", lambda: cancelscope.from_text(CANCELLED)),
    ("kind_of_us", "cancelscope.kind_of()", lambda: cancelscope.kind_of(EXAMPLE)),
]
ASYNC_CELLS = [
    ("cancel_sleep_us", "create_task(sleep) + cancel + await", cancel_sleep),
    ("cancel_event_us", "create_task(Event.wait) + cancel + await", cancel_event),
    ("timeout_zero_us", "asyncio.timeout(0) to TimeoutError", timeout_zero),
    ("wait_for_zero_us", "wait_for(sleep, 0) to TimeoutError", wait_for_zero),
    ("shield_cancel_us", "shield(inner) + cancel outer", shield_cancel),
    ("taskgroup_fail_us", "TaskGroup one child ValueError", taskgroup_fail),
]


def main() -> None:
    sessions = 5
    rounds = 9
    cells: dict[str, dict] = {}
    for key, label, fn in SYNC_CELLS:
        values: list[float] = []
        session_medians: list[float] = []
        for _session in range(sessions):
            local = []
            for _round in range(rounds):
                started = time.perf_counter_ns()
                fn()
                local.append((time.perf_counter_ns() - started) / 1000.0)
            values.extend(local)
            session_medians.append(sorted(local)[len(local) // 2])
        stats = summarise(values, 2)
        cells[key] = {
            "label": label, "outcome": "ok",
            "median_us": stats["median"], "min_us": stats["min"], "max_us": stats["max"],
            "session_low_us": round(min(session_medians), 2),
            "session_high_us": round(max(session_medians), 2),
            "calls_per_s": int(1_000_000 / stats["median"]) if stats["median"] else 0,
        }
        print(f"{key:20s} median {stats['median']:8.2f} µs  {stats['min']:.2f}-{stats['max']:.2f}")
    for key, label, fn in ASYNC_CELLS:
        values = []
        session_medians = []
        for _session in range(sessions):
            local = []

            async def run_one():
                started = time.perf_counter_ns()
                await fn()
                return (time.perf_counter_ns() - started) / 1000.0

            for _round in range(rounds):
                local.append(asyncio.run(run_one()))
            values.extend(local)
            session_medians.append(sorted(local)[len(local) // 2])
        stats = summarise(values, 2)
        cells[key] = {
            "label": label, "outcome": "ok",
            "median_us": stats["median"], "min_us": stats["min"], "max_us": stats["max"],
            "session_low_us": round(min(session_medians), 2),
            "session_high_us": round(max(session_medians), 2),
            "calls_per_s": int(1_000_000 / stats["median"]) if stats["median"] else 0,
        }
        print(f"{key:20s} median {stats['median']:8.2f} µs  {stats['min']:.2f}-{stats['max']:.2f}")
    payload = {
        "meta": {"cells": len(SYNC_CELLS) + len(ASYNC_CELLS), "sessions": sessions,
                 "rounds_each": rounds,
                 "runs_total": (len(SYNC_CELLS) + len(ASYNC_CELLS)) * sessions * rounds},
        "cells": cells,
    }
    save("12_timing.json", payload)


if __name__ == "__main__":
    main()
