#!/usr/bin/env python3
"""run_coroutine_threadsafe(): same-thread wait and other-thread control, printed as JSON."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import sys
import threading
import time

TIMEOUT_S = 0.3


async def noop() -> str:
    await asyncio.sleep(0)
    return "pong"


def same_thread() -> dict:
    """Call run_coroutine_threadsafe() from the thread that runs the loop, then wait."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    box: dict = {}

    def callback() -> None:
        future = asyncio.run_coroutine_threadsafe(noop(), loop)
        start = time.perf_counter()
        try:
            box["value"] = future.result(timeout=TIMEOUT_S)
            box["outcome"] = "returned"
        except concurrent.futures.TimeoutError:
            box["outcome"] = "TimeoutError"
            box["exc"] = "TimeoutError"
        box["elapsed_ms"] = round((time.perf_counter() - start) * 1000, 1)
        box["done_at_timeout"] = future.done()
        box["loop"] = loop
        box["future"] = future
        # Let the loop finish the coroutine, then stop.
        future.add_done_callback(lambda _f: loop.call_soon(loop.stop))

    loop.call_soon(callback)
    loop.run_forever()
    asyncio.set_event_loop(None)
    loop.close()
    box.pop("loop")
    box.pop("future")
    box["result"] = (f"{box['outcome']} after {box['elapsed_ms']} ms "
                     f"(timeout {int(TIMEOUT_S * 1000)} ms) done_at_timeout={box['done_at_timeout']}")
    return box


def other_thread() -> dict:
    """Call run_coroutine_threadsafe() from another thread while the loop runs."""
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, name="loop-owner")
    thread.start()
    try:
        start = time.perf_counter()
        future = asyncio.run_coroutine_threadsafe(noop(), loop)
        value = future.result(timeout=5)
        elapsed_ms = round((time.perf_counter() - start) * 1000, 3)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
        loop.close()
    return {"outcome": "returned", "value": value, "elapsed_ms": elapsed_ms,
            "result": f"returned {value} in {elapsed_ms} ms from another thread"}


def main() -> None:
    name = sys.argv[1]
    row = same_thread() if name == "same_thread" else other_thread()
    row["case"] = name
    print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    main()
