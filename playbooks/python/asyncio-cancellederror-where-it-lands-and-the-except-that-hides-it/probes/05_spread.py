"""Ten await points x 5 sessions x 5 runs: cancel() to CancelledError delivery, in microseconds.

    python3 probes/05_spread.py    # writes results/05_spread.json (the latency standard)
"""
from __future__ import annotations

import asyncio
import importlib.util
import pathlib
import time

from common import save, summarise

_spec = importlib.util.spec_from_file_location("probe03", pathlib.Path(__file__).with_name(
    "03_awaitables.py"))
probe03 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(probe03)


async def measure(setup) -> float:
    state: dict = {}

    async def worker():
        try:
            await setup(state)
        except asyncio.CancelledError:
            state["delivered_ns"] = time.perf_counter_ns()
            raise

    task = asyncio.create_task(worker())
    while not state.get("ready"):
        await asyncio.sleep(0.001)
    if "server" in state:
        while not state.get("server_ready"):
            await asyncio.sleep(0.001)
    started = time.perf_counter_ns()
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    elapsed = (state.get("delivered_ns", started) - started) / 1000.0
    if "server" in state:
        state["writer"].close()
        state["server"].close()
        await asyncio.sleep(0)
    if "thread_done" in state:
        while not state["thread_done"]:
            await asyncio.sleep(0.01)
    return elapsed


async def one_session(setup, runs: int) -> list[float]:
    return [await measure(setup) for _ in range(runs)]


def main() -> None:
    sessions = 5
    runs_each = 5
    cells: dict[str, dict] = {}
    for name, label, setup, kind in probe03.AWAITABLES:
        all_values: list[float] = []
        session_medians: list[float] = []
        for _session in range(sessions):
            values = asyncio.run(one_session(setup, runs_each))
            all_values.extend(values)
            ordered = sorted(values)
            session_medians.append(ordered[len(ordered) // 2])
        stats = summarise(all_values, 2)
        cells[name] = {
            "label": label, "kind": kind, "outcome": "CancelledError",
            "median": stats["median"], "min": stats["min"], "max": stats["max"],
            "session_low": round(min(session_medians), 2),
            "session_high": round(max(session_medians), 2),
            "runs": runs_each * sessions, "sessions": sessions, "unit": "µs",
        }
        print(f"{name:20s} median {stats['median']:8.2f} µs  {stats['min']:.2f}-{stats['max']:.2f}  "
              f"session {min(session_medians):.2f}-{max(session_medians):.2f}")
    payload = {
        "meta": {"cells": len(probe03.AWAITABLES), "sessions": sessions, "runs_each": runs_each,
                 "runs_total": len(probe03.AWAITABLES) * sessions * runs_each},
        "cells": cells,
    }
    save("05_spread.json", payload)


if __name__ == "__main__":
    main()
