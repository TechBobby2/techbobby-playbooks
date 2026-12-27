"""8 state cases x 5 runs: the corrected shield handler, its uncancel variant, a TimeoutError
that carries cancelling() 1, a normal return, the caller's own cancel through try/except
and gather, gather(return_exceptions=True) hiding a ValueError, and a second cancel arriving
while the shield handler awaits inner (plain await vs asyncio.shield()).

    python3 probes/15_state_cases.py    # writes results/15_state_cases.json
"""
from __future__ import annotations

import asyncio
import time

from common import save

RUNS_EACH = 5


async def shield_await_inner_reraise() -> dict:
    """The corrected pattern: catch shield's CancelledError, await inner, re-raise."""

    async def inner():
        await asyncio.sleep(0.08)
        return "inner-done"

    async def outer(inner_task):
        try:
            await asyncio.shield(inner_task)
        except asyncio.CancelledError:
            await inner_task
            raise

    inner_task = asyncio.create_task(inner())
    outer_task = asyncio.create_task(outer(inner_task))
    await asyncio.sleep(0.01)
    outer_task.cancel()
    started = time.monotonic()
    try:
        await outer_task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    finished = time.monotonic()
    inner_result = ""
    if inner_task.done() and not inner_task.cancelled():
        inner_result = str(inner_task.result())
    return {"outcome": outcome, "cancelled": outer_task.cancelled(),
            "cancelling": outer_task.cancelling(),
            "inner_cancelled": inner_task.cancelled(), "inner_result": inner_result,
            "elapsed_ms": round((finished - started) * 1000, 1)}


async def shield_return_inner_uncancel() -> dict:
    """The result case: await inner, uncancel() to take ownership, return the value."""

    async def inner():
        await asyncio.sleep(0.08)
        return "inner-done"

    async def outer(inner_task):
        try:
            return await asyncio.shield(inner_task)
        except asyncio.CancelledError:
            value = await inner_task
            asyncio.current_task().uncancel()
            return value

    inner_task = asyncio.create_task(inner())
    outer_task = asyncio.create_task(outer(inner_task))
    await asyncio.sleep(0.01)
    outer_task.cancel()
    started = time.monotonic()
    value = await outer_task
    finished = time.monotonic()
    return {"outcome": "returned", "returned_value": value,
            "cancelled": outer_task.cancelled(), "cancelling": outer_task.cancelling(),
            "inner_cancelled": inner_task.cancelled(),
            "elapsed_ms": round((finished - started) * 1000, 1)}


async def timeout_prior_cancel() -> dict:
    """Swallow one cancel (count stays 1), then a timeout expires: TimeoutError at count 1."""
    state: dict = {}

    async def worker():
        task = asyncio.current_task()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            state["swallowed"] = True
        async with asyncio.timeout(0.05):
            state["cancelling_at_entry"] = task.cancelling()
            await asyncio.sleep(1)

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    try:
        await task
        outcome = "returned"
    except TimeoutError:
        outcome = "TimeoutError"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "swallowed": state.get("swallowed", False),
            "cancelling_at_entry": state.get("cancelling_at_entry", -1),
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def normal_return_no_cancel() -> dict:
    """The control: a task that returns without any cancel also reports cancelling() 0."""

    async def worker():
        await asyncio.sleep(0)
        return "normal"

    task = asyncio.create_task(worker())
    value = await task
    return {"outcome": "returned", "returned_value": value,
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def caller_try_except_cancel() -> dict:
    """The caller is cancelled while it awaits the cancelled task; its try/except swallows it."""

    async def worker():
        await asyncio.sleep(10)

    async def waiter(worker_task):
        try:
            await worker_task
            return "done"
        except asyncio.CancelledError:
            return "swallowed-outer"

    worker_task = asyncio.create_task(worker())
    waiter_task = asyncio.create_task(waiter(worker_task))
    await asyncio.sleep(0.01)
    waiter_task.cancel()
    value = await waiter_task
    return {"outcome": "returned", "returned_value": value,
            "waiter_cancelled": waiter_task.cancelled(),
            "waiter_cancelling": waiter_task.cancelling(),
            "worker_cancelled": worker_task.cancelled(),
            "worker_cancelling": worker_task.cancelling()}


async def caller_gather_keeps_cancel() -> dict:
    """The same caller cancellation through gather(return_exceptions=True): it propagates."""

    async def worker():
        await asyncio.sleep(10)

    async def waiter(worker_task):
        return await asyncio.gather(worker_task, return_exceptions=True)

    worker_task = asyncio.create_task(worker())
    waiter_task = asyncio.create_task(waiter(worker_task))
    await asyncio.sleep(0.01)
    waiter_task.cancel()
    try:
        await waiter_task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    return {"outcome": outcome, "waiter_cancelled": waiter_task.cancelled(),
            "waiter_cancelling": waiter_task.cancelling(),
            "worker_cancelled": worker_task.cancelled(),
            "worker_cancelling": worker_task.cancelling()}


async def gather_hides_real_exception() -> dict:
    """gather(return_exceptions=True) puts a real exception raised in cleanup in the list."""

    async def worker():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            raise ValueError("cleanup failed") from None

    task = asyncio.create_task(worker())
    await asyncio.sleep(0.01)
    task.cancel()
    result = await asyncio.gather(task, return_exceptions=True)
    item = result[0]
    return {"outcome": "returned", "returned_value": type(item).__name__ + ": " + str(item),
            "cancelled": task.cancelled(), "cancelling": task.cancelling()}


async def shield_second_cancel_in_handler() -> dict:
    """A second cancel during the handler: plain await inner_task cancels inner, shield() keeps it.

    Each run cancels the outer task at 0.01 s and again 0.03 s later, while the handler is
    awaiting the 0.08 s inner task. The plain form awaits inner_task directly, so the second
    cancel is delivered to inner as well; the guarded form awaits asyncio.shield(inner_task),
    so the second cancel cancels only that shield and inner finishes its work. The fields
    outcome/cancelled/cancelling/inner_* describe the guarded handler; plain_* the plain one.
    """

    async def run(handler_shields: bool) -> dict:
        async def inner():
            await asyncio.sleep(0.08)
            return "inner-done"

        async def guarded_outer(inner_task):
            try:
                await asyncio.shield(inner_task)
            except asyncio.CancelledError:
                await asyncio.shield(inner_task)
                raise

        async def plain_outer(inner_task):
            try:
                await asyncio.shield(inner_task)
            except asyncio.CancelledError:
                await inner_task
                raise

        outer = guarded_outer if handler_shields else plain_outer
        inner_task = asyncio.create_task(inner())
        outer_task = asyncio.create_task(outer(inner_task))
        await asyncio.sleep(0.01)
        outer_task.cancel()
        await asyncio.sleep(0.03)
        outer_task.cancel()
        try:
            await outer_task
            outcome = "returned"
        except asyncio.CancelledError:
            outcome = "CancelledError"
        inner_cancelled = inner_task.cancelled()
        inner_result = ""
        if not inner_cancelled:
            inner_result = str(await inner_task)
        return {"outcome": outcome, "cancelled": outer_task.cancelled(),
                "cancelling": outer_task.cancelling(),
                "inner_cancelled": inner_cancelled, "inner_result": inner_result}

    plain = await run(False)
    guarded = await run(True)
    return {"outcome": guarded["outcome"], "cancelled": guarded["cancelled"],
            "cancelling": guarded["cancelling"], "inner_cancelled": guarded["inner_cancelled"],
            "inner_result": guarded["inner_result"],
            "plain_outcome": plain["outcome"], "plain_cancelled": plain["cancelled"],
            "plain_cancelling": plain["cancelling"],
            "plain_inner_cancelled": plain["inner_cancelled"],
            "plain_inner_result": plain["inner_result"]}


CELLS = [
    ("shield_await_inner_reraise", "catch shield's CancelledError, await inner, raise",
     shield_await_inner_reraise),
    ("shield_return_inner_uncancel", "catch shield's CancelledError, await inner, uncancel(), return",
     shield_return_inner_uncancel),
    ("timeout_prior_cancel", "swallow one cancel, then timeout(0.05) expires",
     timeout_prior_cancel),
    ("normal_return_no_cancel", "returns with no cancel at all (control)", normal_return_no_cancel),
    ("caller_try_except_cancel", "caller cancelled while awaiting one task, try/except returns",
     caller_try_except_cancel),
    ("caller_gather_keeps_cancel", "caller cancelled while awaiting gather, CancelledError out",
     caller_gather_keeps_cancel),
    ("gather_hides_real_exception", "cleanup raises ValueError inside gather(return_exceptions=True)",
     gather_hides_real_exception),
    ("shield_second_cancel_in_handler",
     "second cancel during the handler: plain await inner_task vs await asyncio.shield(inner_task)",
     shield_second_cancel_in_handler),
]

SIGNATURE = ("outcome", "returned_value", "cancelled", "cancelling", "inner_cancelled",
             "inner_result", "swallowed", "cancelling_at_entry", "waiter_cancelled",
             "waiter_cancelling", "worker_cancelled", "worker_cancelling",
             "plain_outcome", "plain_cancelled", "plain_cancelling", "plain_inner_cancelled",
             "plain_inner_result")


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
        print(f"{name:30s} {record['outcome']:15s} {identical}/{RUNS_EACH} "
              f"cancelled={record.get('cancelled')} cancelling={record.get('cancelling')} "
              f"value={record.get('returned_value', '')!r}")
    meta = {"cells": len(CELLS), "runs_each": RUNS_EACH, "calls": len(CELLS) * RUNS_EACH,
            "all_identical": all_identical}
    save("15_state_cases.json", {"meta": meta, "cells": cells})
    print(meta)


if __name__ == "__main__":
    main()
