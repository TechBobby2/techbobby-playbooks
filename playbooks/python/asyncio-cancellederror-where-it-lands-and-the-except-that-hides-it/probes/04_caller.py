"""9 caller-side cells x 5 runs: what the code that awaits or reads a cancelled task sees.

    python3 probes/04_caller.py    # writes results/04_caller.json
"""
from __future__ import annotations

import asyncio
import json
import time

from common import save

RUNS_EACH = 5


async def _cancelled_task():
    async def worker():
        try:
            await asyncio.sleep(10)
        finally:
            pass

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    return task


async def result_before_delivery() -> dict:
    async def worker():
        await asyncio.sleep(10)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    try:
        task.result()
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    except asyncio.InvalidStateError:
        outcome = "InvalidStateError"
    pending = not task.done()
    try:
        await task
    except asyncio.CancelledError:
        pass
    return {"outcome": outcome, "pending_right_after_cancel": pending,
            "task_cancelled": task.cancelled()}


async def await_cancelled_task() -> dict:
    task = await _cancelled_task()
    try:
        await task
        outcome = "returned"
        msg = ""
    except asyncio.CancelledError as exc:
        outcome = "CancelledError"
        msg = str(exc)
    caller = asyncio.current_task()
    return {"outcome": outcome, "msg": msg, "caller_cancelled": caller.cancelled(),
            "caller_cancelling": caller.cancelling(), "task_cancelled": task.cancelled()}


async def await_cancelled_task_twice() -> dict:
    task = await _cancelled_task()
    results = []
    for _ in range(2):
        try:
            await task
            results.append("returned")
        except asyncio.CancelledError:
            results.append("CancelledError")
    return {"outcome": results[0], "second_await": results[1],
            "task_cancelled": task.cancelled(), "task_done": task.done()}


async def result_after_cancel() -> dict:
    task = await _cancelled_task()
    try:
        task.result()
        outcome = "returned"
    except asyncio.CancelledError as exc:
        outcome = "CancelledError"
        msg = str(exc)
    return {"outcome": outcome, "msg": msg, "task_cancelled": task.cancelled()}


async def exception_after_cancel() -> dict:
    task = await _cancelled_task()
    try:
        task.exception()
        outcome = "returned"
    except asyncio.CancelledError as exc:
        outcome = "CancelledError"
        msg = str(exc)
    return {"outcome": outcome, "msg": msg, "task_cancelled": task.cancelled()}


async def cancel_after_done() -> dict:
    async def worker():
        return "value"

    task = asyncio.create_task(worker())
    value = await task
    ret = task.cancel()
    return {"outcome": "NoException", "cancel_ret": ret, "value_kept": task.result() == value,
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def cancelled_and_cancelling() -> dict:
    task = await _cancelled_task()
    try:
        await task
    except asyncio.CancelledError:
        pass
    return {"outcome": "CancelledError", "cancelled": task.cancelled(),
            "cancelling": task.cancelling(), "done": task.done()}


async def await_from_other_task() -> dict:
    task = await _cancelled_task()

    async def waiter():
        try:
            await task
            return "returned"
        except asyncio.CancelledError:
            me = asyncio.current_task()
            return {"caught": "CancelledError", "waiter_cancelling": me.cancelling(),
                    "waiter_cancelled": me.cancelled()}

    outcome = await asyncio.create_task(waiter())
    return {"outcome": "CancelledError", "waiter_caught": outcome["caught"],
            "waiter_cancelling": outcome["waiter_cancelling"],
            "waiter_cancelled": outcome["waiter_cancelled"]}


def leftover_run() -> dict:
    started = time.monotonic()
    # The state dict is filled by the background task's finally block as asyncio.run shuts down.
    holder: dict = {}

    async def main():
        async def background():
            try:
                await asyncio.sleep(10)
            finally:
                holder["bg_cleanup"] = True

        task = asyncio.create_task(background())
        await asyncio.sleep(0.01)
        return task

    task = asyncio.run(main())
    return {"outcome": "returned", "bg_cleanup": bool(holder.get("bg_cleanup", False)),
            "bg_cancelled": task.cancelled(), "bg_cancelling": task.cancelling(),
            "elapsed_ms": round((time.monotonic() - started) * 1000, 1)}


CELLS = [
    ("await_cancelled_task", "await task (cancelled)", await_cancelled_task),
    ("await_cancelled_task_twice", "await task twice", await_cancelled_task_twice),
    ("result_after_cancel", "task.result() after cancel", result_after_cancel),
    ("result_before_delivery", "task.result() right after cancel()", result_before_delivery),
    ("exception_after_cancel", "task.exception() after cancel", exception_after_cancel),
    ("cancel_after_done", "task.cancel() after done", cancel_after_done),
    ("cancelled_and_cancelling", "task.cancelled() / cancelling()", cancelled_and_cancelling),
    ("await_from_other_task", "another task awaits it", await_from_other_task),
    ("asyncio_run_leftover", "asyncio.run() with a leftover task", None),
]

SIGNATURE = ("outcome", "msg", "caller_cancelled", "caller_cancelling", "task_cancelled",
             "second_await", "task_done", "cancel_ret", "value_kept", "cancelled", "cancelling",
             "done", "waiter_caught", "waiter_cancelling", "waiter_cancelled", "bg_cleanup",
             "bg_cancelled", "bg_cancelling", "pending_right_after_cancel")


def main() -> None:
    cells: dict[str, dict] = {}
    all_identical = True
    for name, label, fn in CELLS:
        runs = [leftover_run() if fn is None else asyncio.run(fn()) for _ in range(RUNS_EACH)]
        first = runs[0]
        identical = sum(1 for run in runs
                        if all(run.get(key) == first.get(key) for key in SIGNATURE))
        record = {"label": label, "runs": RUNS_EACH, "identical_runs": identical}
        for key in SIGNATURE:
            if key in first:
                record[key] = first[key]
        if "elapsed_ms" in first:
            elapsed = [run["elapsed_ms"] for run in runs]
            record["elapsed_min_ms"] = min(elapsed)
            record["elapsed_max_ms"] = max(elapsed)
        cells[name] = record
        if identical != RUNS_EACH:
            all_identical = False
        print(f"{name:28s} {record['outcome']:15s} {identical}/{RUNS_EACH} "
              f"cancelled={record.get('cancelled', record.get('task_cancelled'))}")
    meta = {"cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
            "all_identical": all_identical}
    save("04_caller.json", {"meta": meta, "cells": cells})
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
