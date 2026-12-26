"""Re-measure the microsecond latency cells across 5 sessions of 5 runs.

    python3 probes/14_spread.py    # writes results/14_spread.json

The concurrency, cancel and pool probes record five runs per cell in one process. The error
and second-call latencies move with the event loop scheduler, so this probe repeats the same
call shapes in 5 separate sessions of 5 runs (25 values per cell) and writes the median with
the min-to-max range and the session low and high for each cell.
"""
from __future__ import annotations

import asyncio
import importlib
import pathlib
import statistics
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import pgprobe  # noqa: E402
from common import save  # noqa: E402

collision = importlib.import_module("02_collision")
cancel = importlib.import_module("03_cancel")
pool = importlib.import_module("04_pool")

SESSIONS = 5
RUNS = 5
GATHER_SIZES = (2, 3, 5, 10, 20)
FORM_PAIRS = (
    ("fetchval", "fetchval"), ("execute", "fetchval"), ("fetch", "fetchval"),
    ("fetchrow", "fetchval"), ("executemany", "fetchval"), ("fetchval", "execute"),
    ("fetchval", "fetch"), ("fetchval", "fetchrow"), ("fetchval", "executemany"),
)


def build_cells(cluster: "pgprobe.Cluster") -> list[tuple[str, str, object]]:
    cells: list[tuple[str, str, object]] = []

    for size in GATHER_SIZES:
        async def gather_error(size=size) -> float:
            run = await collision.one_gather_run(cluster, size)
            return statistics.median([item["us"] for item in run["results"]
                                      if item["kind"] == "error"])
        cells.append((f"gather{size}_error_us", "us", gather_error))

    async def gather5_next() -> float:
        run = await collision.one_gather_run(cluster, 5)
        return float(run["next_us"])
    cells.append(("gather5_next_us", "us", gather5_next))

    for first, second in FORM_PAIRS:
        async def form_second(first=first, second=second) -> float:
            run = await collision.one_call_form_run(cluster, first, second)
            return float(run["second_record"]["us"])
        cells.append((f"form_{first}_then_{second}_us", "us", form_second))

    async def cursor_first() -> float:
        run = await collision.cursor_first_run(cluster)
        return float(run["second_record"]["us"])
    cells.append(("form_cursor_first_us", "us", cursor_first))

    async def transaction_begin() -> float:
        run = await collision.transaction_first_run(cluster)
        return float(run["second_record"]["us"])
    cells.append(("form_transaction_begin_us", "us", transaction_begin))

    async def cancel_immediate() -> float:
        run = await cancel.cancel_no_await_immediate(cluster)
        return float(run["immediate"]["us"])
    cells.append(("cancel_immediate_us", "us", cancel_immediate))

    for size in (2, 5):
        async def proxy_error(size=size) -> float:
            run = await pool.proxy_gather(cluster, size)
            return statistics.median([item["us"] for item in run["results"]
                                      if item["kind"] == "error"])
        cells.append((f"proxy_gather{size}_us", "us", proxy_error))

    async def use_after_release() -> float:
        run = await pool.use_after_release(cluster)
        return float(run["second"]["us"])
    cells.append(("use_after_release_us", "us", use_after_release))

    async def exit_with_task() -> float:
        run = await pool.exit_with_task(cluster)
        return float(run["task"]["us"])
    cells.append(("exit_with_task_us", "us", exit_with_task))
    return cells


def summarise(values: list[float]) -> dict:
    sessions = [statistics.median(values[index * RUNS:(index + 1) * RUNS])
                for index in range(SESSIONS)]
    return {"median": round(statistics.median(values), 2), "min": round(min(values), 2),
            "max": round(max(values), 2), "session_low": round(min(sessions), 2),
            "session_high": round(max(sessions), 2), "runs": len(values),
            "sessions": SESSIONS}


def main() -> None:
    cells: dict = {}
    with pgprobe.Cluster("spread") as cluster:
        plan = build_cells(cluster)
        for name, unit, maker in plan:
            values = []
            for _session in range(SESSIONS):
                for _run in range(RUNS):
                    values.append(float(asyncio.run(maker())))
            record = summarise(values)
            record["unit"] = unit
            cells[name] = record
            print(f"{name:34} median={record['median']:8.2f} min={record['min']:8.2f} "
                  f"max={record['max']:8.2f} session={record['session_low']:.2f}-"
                  f"{record['session_high']:.2f} {unit}")
    forms = {name: record for name, record in cells.items()
             if name.startswith("form_") and name.endswith("_us")}
    fastest = min(forms, key=lambda name: forms[name]["median"])
    slowest = max(forms, key=lambda name: forms[name]["median"])
    payload = {"meta": {"cells": len(cells), "sessions": SESSIONS, "runs_each": RUNS,
                        "runs_total": SESSIONS * RUNS, "gather_sizes": list(GATHER_SIZES),
                        "sleep_s": collision.SLEEP_S, "settle_s": collision.SETTLE_S,
                        "cancel_after_s": cancel.CANCEL_AFTER_S, "form_cells": len(forms),
                        "form_fastest": fastest, "form_fastest_us": forms[fastest]["median"],
                        "form_slowest": slowest, "form_slowest_us": forms[slowest]["median"]},
               "cells": cells, "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    save("14_spread.json", payload)
    print(f"saved results/14_spread.json cells={len(cells)} "
          f"runs={len(cells) * SESSIONS * RUNS}")


if __name__ == "__main__":
    main()
