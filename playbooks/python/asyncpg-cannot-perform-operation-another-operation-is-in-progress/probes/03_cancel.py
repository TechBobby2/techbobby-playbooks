"""Cancellation and timeouts on one asyncpg Connection: what the next call meets, and when.

    python3 probes/03_cancel.py    # writes results/03_cancel.json
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402
from common import describe, summarise  # noqa: E402

OUT = pgprobe.RESULTS / "03_cancel.json"
RUNS = 5
SLEEP_S = 1.0
CANCEL_AFTER_S = 0.05
TIMEOUT_S = 0.1
BUSY_S = 0.05


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 2)


async def cancel_await_next(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
        await asyncio.sleep(CANCEL_AFTER_S)
        t0 = time.perf_counter()
        task.cancel()
        try:
            await task
            cancelled = "no-exception"
        except asyncio.CancelledError:
            cancelled = "CancelledError"
        cancel_ms = ms(t0)
        t1 = time.perf_counter()
        value = await conn.fetchval("SELECT 1")
        return {"cancelled": cancelled, "cancel_ms": cancel_ms, "next": value,
                "next_ms": ms(t1), "next_kind": "ok"}
    finally:
        await conn.close()


async def cancel_no_await_immediate(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
        await asyncio.sleep(CANCEL_AFTER_S)
        t0 = time.perf_counter()
        task.cancel()
        try:
            value = await conn.fetchval("SELECT 1")
            immediate = {"kind": "ok", "value": value, "us": round((time.perf_counter() - t0) * 1e6, 2)}
        except Exception as exc:                                      # noqa: BLE001
            immediate = {"kind": "error", "us": round((time.perf_counter() - t0) * 1e6, 2),
                         **describe(exc)}
        await asyncio.sleep(0.001)
        t1 = time.perf_counter()
        try:
            value = await conn.fetchval("SELECT 1")
            after_yield = {"kind": "ok", "value": value, "ms": ms(t1)}
        except Exception as exc:                                      # noqa: BLE001
            after_yield = {"kind": "error", "ms": ms(t1), **describe(exc)}
        try:
            await task
            cancelled = "no-exception"
        except asyncio.CancelledError:
            cancelled = "CancelledError"
        return {"immediate": immediate, "after_yield_1ms": after_yield, "cancelled": cancelled}
    finally:
        await conn.close()


async def cancel_no_await_poll(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
        await asyncio.sleep(CANCEL_AFTER_S)
        t0 = time.perf_counter()
        task.cancel()
        attempts = 0
        errors = 0
        last_error = None
        while attempts < 2000:
            attempts += 1
            try:
                await conn.fetchval("SELECT 1")
                break
            except Exception as exc:                                  # noqa: BLE001
                errors += 1
                last_error = describe(exc)
            await asyncio.sleep(0.001)
        window_ms = ms(t0)
        try:
            await task
            cancelled = "no-exception"
        except asyncio.CancelledError:
            cancelled = "CancelledError"
        return {"window_ms": window_ms, "attempts": attempts, "errors": errors,
                "error_class": last_error["class"] if last_error else None,
                "error_message": last_error["message"] if last_error else None,
                "cancelled": cancelled}
    finally:
        await conn.close()


async def cancel_busy_retry(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
        await asyncio.sleep(CANCEL_AFTER_S)
        t0 = time.perf_counter()
        task.cancel()
        attempts = 0
        errors = 0
        while (time.perf_counter() - t0) < BUSY_S and attempts < 500000:
            attempts += 1
            try:
                await conn.fetchval("SELECT 1")
                break
            except Exception:                                         # noqa: BLE001
                errors += 1
        busy_ms = ms(t0)
        await asyncio.sleep(0.001)
        t1 = time.perf_counter()
        try:
            value = await conn.fetchval("SELECT 1")
            after = {"kind": "ok", "value": value, "ms": ms(t1)}
        except Exception as exc:                                      # noqa: BLE001
            after = {"kind": "error", "ms": ms(t1), **describe(exc)}
        try:
            await task
            cancelled = "no-exception"
        except asyncio.CancelledError:
            cancelled = "CancelledError"
        return {"busy_ms": busy_ms, "attempts": attempts, "errors": errors,
                "after_yield_1ms": after, "cancelled": cancelled}
    finally:
        await conn.close()


async def wait_for_next(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        t0 = time.perf_counter()
        try:
            await asyncio.wait_for(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"), TIMEOUT_S)
            raised = "no-exception"
            message = ""
        except Exception as exc:                                      # noqa: BLE001
            raised = type(exc).__name__
            message = str(exc) or ""
        first_ms = ms(t0)
        t1 = time.perf_counter()
        value = await conn.fetchval("SELECT 1")
        return {"raised": raised, "message": message, "first_ms": first_ms,
                "next": value, "next_ms": ms(t1), "next_kind": "ok"}
    finally:
        await conn.close()


async def timeout_param_next(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        t0 = time.perf_counter()
        try:
            await conn.fetchval(f"SELECT pg_sleep({SLEEP_S})", timeout=TIMEOUT_S)
            raised = "no-exception"
            message = ""
        except Exception as exc:                                      # noqa: BLE001
            raised = type(exc).__name__
            message = str(exc) or ""
        first_ms = ms(t0)
        t1 = time.perf_counter()
        value = await conn.fetchval("SELECT 1")
        return {"raised": raised, "message": message, "first_ms": first_ms,
                "next": value, "next_ms": ms(t1), "next_kind": "ok"}
    finally:
        await conn.close()


async def asyncio_timeout_next(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        t0 = time.perf_counter()
        try:
            async with asyncio.timeout(TIMEOUT_S):
                await conn.fetchval(f"SELECT pg_sleep({SLEEP_S})")
            raised = "no-exception"
            message = ""
        except Exception as exc:                                      # noqa: BLE001
            raised = type(exc).__name__
            message = str(exc) or ""
        first_ms = ms(t0)
        t1 = time.perf_counter()
        value = await conn.fetchval("SELECT 1")
        return {"raised": raised, "message": message, "first_ms": first_ms,
                "next": value, "next_ms": ms(t1), "next_kind": "ok"}
    finally:
        await conn.close()


async def timeout_in_tx(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        async with conn.transaction():
            t0 = time.perf_counter()
            try:
                await conn.fetchval(f"SELECT pg_sleep({SLEEP_S})", timeout=TIMEOUT_S)
                raised = "no-exception"
            except Exception as exc:                                  # noqa: BLE001
                raised = type(exc).__name__
            first_ms = ms(t0)
            try:
                await conn.fetchval("SELECT 1")
                inside = {"kind": "ok"}
            except Exception as exc:                                  # noqa: BLE001
                inside = {"kind": "error", **describe(exc)}
        after = await conn.fetchval("SELECT 1")
        return {"raised": raised, "first_ms": first_ms, "inside_tx": inside, "after": after}
    finally:
        await conn.close()


async def cancel_in_tx(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        async with conn.transaction():
            task = asyncio.create_task(conn.fetchval(f"SELECT pg_sleep({SLEEP_S})"))
            await asyncio.sleep(CANCEL_AFTER_S)
            task.cancel()
            try:
                await task
                cancelled = "no-exception"
            except asyncio.CancelledError:
                cancelled = "CancelledError"
            try:
                await conn.fetchval("SELECT 1")
                inside = {"kind": "ok"}
            except Exception as exc:                                  # noqa: BLE001
                inside = {"kind": "error", **describe(exc)}
        after = await conn.fetchval("SELECT 1")
        return {"cancelled": cancelled, "inside_tx": inside, "after": after}
    finally:
        await conn.close()


def summarise_cell(runs: list[dict], fields: list[str], nested: list[tuple[str, str]] = ()) -> dict:
    out = dict(runs[0])
    for field in fields:
        values = [run[field] for run in runs if isinstance(run.get(field), (int, float))]
        if values:
            out[f"{field}_summary"] = summarise(values, 2)
    for parent, child in nested:
        values = [run[parent][child] for run in runs
                  if isinstance(run.get(parent, {}).get(child), (int, float))]
        if values:
            out[f"{parent}_{child}_summary"] = summarise(values, 2)
    shapes = {json.dumps({k: v for k, v in run.items() if not isinstance(v, (int, float))},
                         sort_keys=True, default=str) for run in runs}
    out["runs"] = RUNS
    out["runs_identical_non_number_fields"] = RUNS if len(shapes) == 1 else len(shapes)
    return out


async def main() -> None:
    cells: dict = {}
    with pgprobe.Cluster("cancel") as cluster:
        plan = [
            ("cancel_await_next", cancel_await_next, ["cancel_ms", "next_ms"], []),
            ("cancel_no_await_immediate", cancel_no_await_immediate, ["immediate.us",
                                                                      "after_yield_1ms.ms"], []),
            ("cancel_no_await_poll", cancel_no_await_poll, ["window_ms", "attempts", "errors"],
             []),
            ("cancel_busy_retry", cancel_busy_retry, ["busy_ms", "attempts", "errors"],
             []),
            ("wait_for_next", wait_for_next, ["first_ms", "next_ms"], []),
            ("timeout_param_next", timeout_param_next, ["first_ms", "next_ms"], []),
            ("asyncio_timeout_next", asyncio_timeout_next, ["first_ms", "next_ms"], []),
            ("timeout_in_tx", timeout_in_tx, ["first_ms"], []),
            ("cancel_in_tx", cancel_in_tx, [], []),
        ]
        for name, maker, fields, nested in plan:
            runs = [await maker(cluster) for _ in range(RUNS)]
            cells[name] = summarise_cell(runs, fields, nested)
            print(name, {k: v for k, v in cells[name].items() if k.endswith("_summary")
                         or k in ("raised", "cancelled", "next_kind")})
            if name in ("cancel_no_await_poll", "cancel_busy_retry"):
                print("  attempts:", [run["attempts"] for run in runs],
                      "errors:", [run["errors"] for run in runs])
    payload = {"meta": {"cells": len(cells), "runs_each": RUNS, "sleep_s": SLEEP_S,
                        "cancel_after_s": CANCEL_AFTER_S, "timeout_s": TIMEOUT_S,
                        "busy_s": BUSY_S},
               "cells": cells}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"saved {OUT} cells={len(cells)}")


if __name__ == "__main__":
    asyncio.run(main())
