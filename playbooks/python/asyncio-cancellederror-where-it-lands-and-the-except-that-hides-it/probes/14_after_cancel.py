"""5 cells x 5 runs: what happens after the first CancelledError was caught.

    python3 probes/14_after_cancel.py    # writes results/14_after_cancel.json
"""
from __future__ import annotations

import asyncio
import json
import time

from common import save

RUNS_EACH = 5


async def cleanup_await_then_reraise() -> dict:
    state: dict = {"steps": []}

    async def worker():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            try:
                state["steps"].append("cleanup-start")
                await asyncio.sleep(0.05)
                state["steps"].append("cleanup-end")
            finally:
                raise

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    started = time.monotonic()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cleanup": " ".join(state["steps"]),
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def second_cancel_interrupts_cleanup() -> dict:
    state: dict = {"steps": []}

    async def worker():
        try:
            await asyncio.sleep(10)
        finally:
            state["steps"].append("cleanup-start")
            await asyncio.sleep(0.2)
            state["steps"].append("cleanup-end")

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.sleep(0.03)
    started = time.monotonic()
    task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "cleanup": " ".join(state["steps"]),
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def uncancel_then_continue_await() -> dict:
    state: dict = {"steps": []}

    async def worker():
        task = asyncio.current_task()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state["uncancel_ret"] = task.uncancel()
            await asyncio.sleep(0.02)
            return f"continued cancelling={task.cancelling()}"

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    started = time.monotonic()
    value = await task
    return {"outcome": "returned", "returned_value": value,
            "uncancel_ret": state["uncancel_ret"],
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def shield_then_await_inner() -> dict:
    async def inner():
        await asyncio.sleep(0.08)
        return "inner-done"

    async def outer(inner_task):
        try:
            await asyncio.shield(inner_task)
        except asyncio.CancelledError:
            return await inner_task

    inner_task = asyncio.create_task(inner())
    outer_task = asyncio.create_task(outer(inner_task))
    await asyncio.sleep(0.01)
    outer_task.cancel()
    started = time.monotonic()
    value = await outer_task
    return {"outcome": "returned", "returned_value": value,
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1),
            "cancelled": outer_task.cancelled(), "cancelling": outer_task.cancelling(),
            "inner_cancelled": inner_task.cancelled()}


async def swallow_then_second_cancel() -> dict:
    state: dict = {}

    async def worker():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state["caught1"] = True
            await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.sleep(0.05)
    state["pending_after_50ms"] = not task.done()
    state["cancelling_after_50ms"] = task.cancelling()
    task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "caught": state.get("caught1", False),
            "pending_after_50ms": state["pending_after_50ms"],
            "cancelling_after_50ms": state["cancelling_after_50ms"],
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


CELLS = [
    ("cleanup_await_then_reraise", "await in cleanup, then re-raise", cleanup_await_then_reraise),
    ("second_cancel_interrupts_cleanup", "second cancel() 30 ms into a 0.2 s cleanup",
     second_cancel_interrupts_cleanup),
    ("uncancel_then_continue_await", "uncancel(), await 0.02 s, return",
     uncancel_then_continue_await),
    ("shield_then_await_inner", "catch shield's CancelledError, await inner",
     shield_then_await_inner),
    ("swallow_then_second_cancel", "caught once, waits again, second cancel()",
     swallow_then_second_cancel),
]

SIGNATURE = ("outcome", "cleanup", "cancelled", "cancelling", "uncancel_ret", "caught",
             "pending_after_50ms", "cancelling_after_50ms", "inner_cancelled", "returned_value")


def main() -> None:
    cells: dict[str, dict] = {}
    all_identical = True
    for name, label, fn in CELLS:
        runs = [asyncio.run(fn()) for _ in range(RUNS_EACH)]
        first = runs[0]
        identical = sum(1 for run in runs
                        if all(run.get(key) == first.get(key) for key in SIGNATURE))
        record = {"label": label, "runs": RUNS_EACH, "identical_runs": identical}
        for key in SIGNATURE:
            if key in first:
                record[key] = first[key]
        elapsed = [run["elapsed_ms"] for run in runs if "elapsed_ms" in run]
        if elapsed:
            record["elapsed_min_ms"] = min(elapsed)
            record["elapsed_max_ms"] = max(elapsed)
        cells[name] = record
        if identical != RUNS_EACH:
            all_identical = False
        print(f"{name:34s} {record['outcome']:15s} {identical}/{RUNS_EACH} "
              f"cleanup={record.get('cleanup')!r} cancelled={record.get('cancelled')} "
              f"cancelling={record.get('cancelling')}")
    meta = {"cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
            "all_identical": all_identical}
    save("14_after_cancel.json", {"meta": meta, "cells": cells})
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
