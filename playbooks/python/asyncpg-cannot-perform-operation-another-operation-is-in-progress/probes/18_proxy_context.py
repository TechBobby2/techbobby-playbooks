"""What one_at_a_time() attaches to an error raised inside its block on a pool proxy.

    python3 probes/18_proxy_context.py    # writes results/18_proxy_context.json

The v3 body yielded inside its ``except TypeError:`` branch (the branch taken for a
PoolConnectionProxy, which cannot be weak-referenced). An exception raised inside the block
then passed out through that branch and carried the TypeError as __context__. The fixed body
picks the lock in the except branch and yields after it. Both bodies run here, five times
each, on a pool proxy whose query raises a real server error (SELECT 1/0); the next SELECT 1
on the same proxy shows the connection survives the error.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import pathlib
import sys
import time
import weakref

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "sandbox"))

import asyncpg  # noqa: E402
import connbusy  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "18_proxy_context.json"
RUNS = 5

LOCKS_V3: "weakref.WeakKeyDictionary[object, asyncio.Lock]" = weakref.WeakKeyDictionary()
_PINNED_V3: "dict[int, list]" = {}


@contextlib.asynccontextmanager
async def one_at_a_time_v3(conn):
    """The v3 body: the yield sits inside the except TypeError branch."""
    try:
        lock = LOCKS_V3.get(conn)
        if lock is None:
            lock = asyncio.Lock()
            LOCKS_V3[conn] = lock
    except TypeError:
        entry = _PINNED_V3.get(id(conn))
        if entry is None or entry[0] is not conn:
            entry = [conn, asyncio.Lock(), 0]
            _PINNED_V3[id(conn)] = entry
        entry[2] += 1
        try:
            async with entry[1]:
                yield conn
        finally:
            entry[2] -= 1
            if entry[2] == 0:
                _PINNED_V3.pop(id(conn), None)
        return
    async with lock:
        yield conn


def context_of(exc: BaseException) -> dict:
    context = exc.__context__
    message = " ".join(str(context).split())[:160] if context is not None else None
    return {"class": type(context).__name__ if context is not None else None,
            "message": message,
            "is_weakref_typeerror": isinstance(context, TypeError) and "weak reference" in str(
                context)}


async def one_run(cluster: "pgprobe.Cluster", lock_cm, pinned: dict, locks) -> dict:
    pool = await asyncpg.create_pool(cluster.uri(), min_size=1, max_size=1)
    try:
        proxy = await pool.acquire()
        try:
            raised = None
            try:
                async with lock_cm(proxy):
                    await proxy.fetchval("SELECT 1/0")
            except Exception as exc:                                  # noqa: BLE001
                raised = {"class": type(exc).__name__,
                          "message": " ".join(str(exc).split())[:160],
                          "context": context_of(exc)}
            after = await proxy.fetchval("SELECT 1")
            return {"raised": raised, "after": after, "pinned_after": len(pinned),
                    "locks_after": len(locks)}
        finally:
            await pool.release(proxy)
    finally:
        await pool.close()


def summarise_cell(runs: list[dict]) -> dict:
    first = runs[0]["raised"]
    context_shapes = {(run["raised"]["context"]["class"], run["raised"]["context"]["message"])
                      for run in runs}
    exc_shapes = {(run["raised"]["class"], run["raised"]["message"]) for run in runs}
    return {
        "exc_class": first["class"], "exc_message": first["message"],
        "context_class": first["context"]["class"],
        "context_message": first["context"]["message"],
        "context_is_weakref_typeerror": all(run["raised"]["context"]["is_weakref_typeerror"]
                                             for run in runs),
        "context_none_runs": sum(1 for run in runs if run["raised"]["context"]["class"] is None),
        "identical_runs": RUNS if len(context_shapes) == 1 and len(exc_shapes) == 1 else 0,
        "after_all_one": all(run["after"] == 1 for run in runs),
        "pinned_after": [run["pinned_after"] for run in runs],
        "locks_after": [run["locks_after"] for run in runs],
        "runs": RUNS,
    }


def main() -> None:
    with pgprobe.Cluster("proxy-context") as cluster:
        v3_runs = [asyncio.run(one_run(cluster, one_at_a_time_v3, _PINNED_V3, LOCKS_V3))
                   for _ in range(RUNS)]
        fixed_runs = [asyncio.run(one_run(cluster, connbusy.one_at_a_time, connbusy._PINNED,
                                          connbusy.LOCKS)) for _ in range(RUNS)]
    payload = {
        "meta": {"runs": RUNS, "cells": 2},
        "cells": {"v3": summarise_cell(v3_runs), "fixed": summarise_cell(fixed_runs)},
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(payload["cells"], ensure_ascii=False, indent=1))
    print("saved results/18_proxy_context.json")


if __name__ == "__main__":
    main()
