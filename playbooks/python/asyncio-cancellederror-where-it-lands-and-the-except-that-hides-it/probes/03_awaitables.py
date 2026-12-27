"""10 await points x 5 runs: cancel() one parked task on each awaitable and record how it wakes.

    python3 probes/03_awaitables.py    # writes results/03_awaitables.json
"""
from __future__ import annotations

import asyncio
import json
import threading
import time

from common import save, summarise

RUNS_EACH = 5


async def _setup_sleep(state: dict):
    state["ready"] = True
    await asyncio.sleep(10)


async def _setup_event(state: dict):
    state["ready"] = True
    await asyncio.Event().wait()


async def _setup_queue(state: dict):
    queue: asyncio.Queue = asyncio.Queue()
    state["ready"] = True
    await queue.get()


async def _setup_lock(state: dict):
    lock = asyncio.Lock()
    await lock.acquire()
    state["lock"] = lock
    state["ready"] = True
    await lock.acquire()


async def _setup_semaphore(state: dict):
    semaphore = asyncio.Semaphore(1)
    await semaphore.acquire()
    state["semaphore"] = semaphore
    state["ready"] = True
    await semaphore.acquire()


async def _setup_condition(state: dict):
    condition = asyncio.Condition()
    await condition.acquire()
    state["condition"] = condition
    state["ready"] = True
    await condition.wait()


async def _setup_future(state: dict):
    loop = asyncio.get_running_loop()
    state["future"] = loop.create_future()
    state["ready"] = True
    await state["future"]


async def _setup_gather(state: dict):
    first = asyncio.create_task(asyncio.sleep(10))
    second = asyncio.create_task(asyncio.sleep(10))
    state["children"] = (first, second)
    state["ready"] = True
    await asyncio.gather(first, second)


async def _setup_stream(state: dict):
    async def hold(reader, writer):
        state["server_ready"] = True
        try:
            await asyncio.sleep(10)
        finally:
            writer.close()

    server = await asyncio.start_server(hold, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    state["server"] = server
    state["writer"] = writer
    state["ready"] = True
    await reader.read(10)


async def _setup_executor(state: dict):
    loop = asyncio.get_running_loop()
    done: list[int] = []
    started = threading.Event()
    state["thread_done"] = done

    def blocker() -> None:
        started.set()
        time.sleep(0.1)
        done.append(time.perf_counter_ns())

    future = loop.run_in_executor(None, blocker)
    while not started.is_set():
        await asyncio.sleep(0.001)
    state["ready"] = True
    await future


AWAITABLES = [
    ("sleep", "await asyncio.sleep(10)", _setup_sleep, ""),
    ("event_wait", "await Event().wait()", _setup_event, ""),
    ("queue_get", "await Queue().get()", _setup_queue, ""),
    ("lock_acquire", "await Lock.acquire() (held)", _setup_lock, ""),
    ("semaphore_acquire", "await Semaphore(1).acquire() (held)", _setup_semaphore, ""),
    ("condition_wait", "await Condition.wait()", _setup_condition, ""),
    ("future_await", "await loop.create_future()", _setup_future, ""),
    ("gather_nested", "await gather(sleep(10), sleep(10))", _setup_gather, ""),
    ("stream_read", "await StreamReader.read(10) (silent peer)", _setup_stream, ""),
    ("run_in_executor", "await loop.run_in_executor(None, time.sleep, 0.1)", _setup_executor,
     "executor"),
]


async def one(setup) -> dict:
    state: dict = {}

    async def worker():
        try:
            await setup(state)
        except asyncio.CancelledError:
            state["delivered_ns"] = time.perf_counter_ns()
            raise

    task = asyncio.create_task(worker())
    deadline = time.monotonic() + 2.0
    while not state.get("ready"):
        if time.monotonic() > deadline:
            raise RuntimeError("worker never became ready")
        await asyncio.sleep(0.001)
    if "server" in state:
        while not state.get("server_ready"):
            await asyncio.sleep(0.001)
    state["cancel_ns"] = time.perf_counter_ns()
    task.cancel()
    try:
        await task
        outcome = "returned"
    except asyncio.CancelledError:
        outcome = "CancelledError"
    delivered = (state.get("delivered_ns", state["cancel_ns"]) - state["cancel_ns"]) / 1000.0
    record = {"outcome": outcome, "cancelled": task.cancelled(), "cancelling": task.cancelling(),
              "delivered_us": round(delivered, 2)}
    if "children" in state:
        record["children_cancelled"] = all(child.cancelled() for child in state["children"])
    if "future" in state:
        record["future_cancelled"] = state["future"].cancelled()
        record["future_done"] = state["future"].done()
    if "lock" in state:
        record["lock_locked"] = state["lock"].locked()
    if "semaphore" in state:
        record["semaphore_value"] = state["semaphore"]._value
    if "server" in state:
        state["writer"].close()
        state["server"].close()
        await asyncio.sleep(0)
    if "thread_done" in state:
        # The thread cannot be interrupted: wait and record when it really ends.
        while not state["thread_done"]:
            await asyncio.sleep(0.01)
        record["executor_thread_ms"] = round(
            (state["thread_done"][0] - state["cancel_ns"]) / 1_000_000, 1)
        record["executor_thread_past_cancel"] = True
    return record


def main() -> None:
    cells: dict[str, dict] = {}
    all_identical = True
    for name, label, setup, kind in AWAITABLES:
        runs = [asyncio.run(one(setup)) for _ in range(RUNS_EACH)]
        us = [run["delivered_us"] for run in runs]
        stats = summarise(us, 2)
        signature = ("outcome", "cancelled", "cancelling", "children_cancelled",
                     "future_cancelled", "lock_locked", "semaphore_value")
        identical = sum(1 for run in runs
                        if all(run.get(key) == runs[0].get(key) for key in signature))
        record = {
            "label": label, "kind": kind, "runs": RUNS_EACH, "identical_runs": identical,
            "outcome": runs[0]["outcome"], "cancelled": runs[0]["cancelled"],
            "cancelling": runs[0]["cancelling"],
            "median_us": stats["median"], "min_us": stats["min"], "max_us": stats["max"],
        }
        for key in ("children_cancelled", "future_cancelled", "future_done", "lock_locked",
                    "semaphore_value", "executor_thread_ms", "executor_thread_past_cancel"):
            if key in runs[0]:
                record[key] = runs[0][key]
        cells[name] = record
        if identical != RUNS_EACH:
            all_identical = False
        print(f"{name:20s} {record['outcome']:15s} cancelled={record['cancelled']} "
              f"median {stats['median']:8.2f} us ({stats['min']:.2f}-{stats['max']:.2f}) "
              f"{identical}/{RUNS_EACH}")
    meta = {"cells": len(AWAITABLES), "runs_each": RUNS_EACH,
            "calls": len(AWAITABLES) * RUNS_EACH, "all_identical": all_identical}
    save("03_awaitables.json", {"meta": meta, "cells": cells})
    print(json.dumps(meta, indent=1))


if __name__ == "__main__":
    main()
