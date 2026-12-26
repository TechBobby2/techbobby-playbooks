"""Concurrent calls on one asyncpg Connection: who wins, who gets InterfaceError, and how fast.

    python3 probes/02_collision.py    # writes results/02_collision.json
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

OUT = pgprobe.RESULTS / "02_collision.json"
RUNS = 5
SLEEP_S = 0.2
GATHER_SIZES = (2, 3, 5, 10, 20)
SETTLE_S = 0.05


def ms(t0: float) -> float:
    return (time.perf_counter() - t0) * 1000.0


def us(t0: float) -> float:
    return (time.perf_counter() - t0) * 1_000_000.0


async def one_gather_run(cluster: "pgprobe.Cluster", size: int) -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        async def worker(index: int) -> dict:
            started = time.perf_counter()
            try:
                value = await conn.fetchval(
                    f"SELECT {index} FROM (SELECT pg_sleep({SLEEP_S})) AS s")
                return {"kind": "ok", "index": index, "value": value,
                        "ms": round(ms(started), 1)}
            except Exception as exc:                                  # noqa: BLE001
                return {"kind": "error", "index": index, "us": round(us(started), 2),
                        "error": describe(exc)}

        results = await asyncio.gather(*[worker(i) for i in range(size)])
        after_started = time.perf_counter()
        after = await conn.fetchval("SELECT 1")
        return {"size": size, "results": results,
                "ok_count": sum(1 for item in results if item["kind"] == "ok"),
                "error_count": sum(1 for item in results if item["kind"] == "error"),
                "winner": next(item["index"] for item in results if item["kind"] == "ok"),
                "next_query": after,
                "next_us": round(us(after_started), 1)}
    finally:
        await conn.close()


async def gather_cell(cluster: "pgprobe.Cluster", size: int) -> dict:
    runs = [await one_gather_run(cluster, size) for _ in range(RUNS)]
    error_us = [item["us"] for run in runs for item in run["results"] if item["kind"] == "error"]
    ok_ms = [item["ms"] for run in runs for item in run["results"] if item["kind"] == "ok"]
    classes = sorted({item["error"]["class"] for run in runs for item in run["results"]
                      if item["kind"] == "error"})
    messages = sorted({item["error"]["message"] for run in runs for item in run["results"]
                       if item["kind"] == "error"})
    sqlstates = sorted({str(item["error"]["sqlstate"]) for run in runs
                        for item in run["results"] if item["kind"] == "error"})
    shapes = {(run["ok_count"], run["error_count"], run["winner"], run["next_query"])
              for run in runs}
    return {
        "size": size,
        "ok_count": runs[0]["ok_count"],
        "error_count": runs[0]["error_count"],
        "winner": runs[0]["winner"],
        "winner_every_run": all(run["winner"] == runs[0]["winner"] for run in runs),
        "next_query": runs[0]["next_query"],
        "next_us_median": summarise([run["next_us"] for run in runs])["median"],
        "error_class": classes[0] if len(classes) == 1 else classes,
        "error_message": messages[0] if len(messages) == 1 else messages,
        "error_sqlstate": sqlstates[0] if len(sqlstates) == 1 else sqlstates,
        "error_us": summarise(error_us),
        "ok_ms": summarise(ok_ms, 1),
        "runs": RUNS,
        "identical_runs": RUNS if len(shapes) == 1 else 0,
    }


async def first_op(conn: "asyncpg.Connection", kind: str):
    if kind == "fetchval":
        return await conn.fetchval(f"SELECT 'first' FROM (SELECT pg_sleep({SLEEP_S})) AS s")
    if kind == "fetch":
        return await conn.fetch(f"SELECT 1 FROM (SELECT pg_sleep({SLEEP_S})) AS s")
    if kind == "fetchrow":
        return await conn.fetchrow(f"SELECT 1 FROM (SELECT pg_sleep({SLEEP_S})) AS s")
    if kind == "execute":
        return await conn.execute(f"SELECT pg_sleep({SLEEP_S})")
    if kind == "executemany":
        return await conn.executemany("SELECT pg_sleep(0.1)", [(), ()])
    raise ValueError(kind)


async def second_op(conn: "asyncpg.Connection", kind: str):
    if kind == "fetchval":
        return await conn.fetchval("SELECT 1")
    if kind == "fetch":
        return await conn.fetch("SELECT 1")
    if kind == "fetchrow":
        return await conn.fetchrow("SELECT 1")
    if kind == "execute":
        return await conn.execute("SELECT 1")
    if kind == "executemany":
        return await conn.executemany("SELECT pg_sleep(0.01)", [()])
    raise ValueError(kind)


async def one_call_form_run(cluster: "pgprobe.Cluster", first: str, second: str) -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        task = asyncio.create_task(first_op(conn, first))
        await asyncio.sleep(SETTLE_S)
        started = time.perf_counter()
        try:
            value = await second_op(conn, second)
            second_record = {"kind": "ok", "value": str(value)[:40], "us": round(us(started), 1)}
        except Exception as exc:                                      # noqa: BLE001
            second_record = {"kind": "error", "us": round(us(started), 2), "error": describe(exc)}
        try:
            await task
            first_ok = True
        except Exception:                                             # noqa: BLE001
            first_ok = False
        after = await conn.fetchval("SELECT 1")
        return {"first": first, "second": second, "second_record": second_record,
                "first_ok": first_ok, "next_query": after}
    finally:
        await conn.close()


async def call_form_cell(cluster: "pgprobe.Cluster", first: str, second: str) -> dict:
    runs = [await one_call_form_run(cluster, first, second) for _ in range(RUNS)]
    errors = [run["second_record"]["error"] for run in runs if run["second_record"]["kind"] == "error"]
    us_values = [run["second_record"]["us"] for run in runs]
    classes = sorted({error["class"] for error in errors})
    messages = sorted({error["message"] for error in errors})
    sqlstates = sorted({str(error["sqlstate"]) for error in errors})
    shapes = {(run["second_record"]["kind"], run["first_ok"], run["next_query"])
              for run in runs}
    return {
        "first": first, "second": second,
        "second_kind": runs[0]["second_record"]["kind"],
        "error_class": classes[0] if len(classes) == 1 else classes,
        "error_message": messages[0] if len(messages) == 1 else messages,
        "error_sqlstate": sqlstates[0] if len(sqlstates) == 1 else sqlstates,
        "second_us": summarise(us_values),
        "first_ok": runs[0]["first_ok"],
        "next_query": runs[0]["next_query"],
        "runs": RUNS,
        "identical_runs": RUNS if len(shapes) == 1 else 0,
    }


async def cursor_first_run(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        async with conn.transaction():
            cursor = await conn.cursor(
                f"SELECT 1 FROM (SELECT pg_sleep({SLEEP_S})) AS s")
            task = asyncio.create_task(cursor.fetch(1))
            await asyncio.sleep(SETTLE_S)
            started = time.perf_counter()
            try:
                value = await conn.fetchval("SELECT 1")
                record = {"kind": "ok", "value": value, "us": round(us(started), 1)}
            except Exception as exc:                                  # noqa: BLE001
                record = {"kind": "error", "us": round(us(started), 2), "error": describe(exc)}
            await task
        after = await conn.fetchval("SELECT 1")
        return {"second_record": record, "next_query": after}
    finally:
        await conn.close()


async def cursor_cell(cluster: "pgprobe.Cluster") -> dict:
    runs = [await cursor_first_run(cluster) for _ in range(RUNS)]
    shapes = {(run["second_record"]["kind"], run["next_query"]) for run in runs}
    errors = [run["second_record"]["error"] for run in runs
              if run["second_record"]["kind"] == "error"]
    us_values = [run["second_record"]["us"] for run in runs]
    classes = sorted({error["class"] for error in errors})
    messages = sorted({error["message"] for error in errors})
    return {
        "first": "cursor.fetch", "second": "fetchval",
        "second_kind": runs[0]["second_record"]["kind"],
        "error_class": classes[0] if len(classes) == 1 else classes,
        "error_message": messages[0] if len(messages) == 1 else messages,
        "error_sqlstate": "None",
        "second_us": summarise(us_values),
        "first_ok": True,
        "next_query": runs[0]["next_query"],
        "runs": RUNS,
        "identical_runs": RUNS if len(shapes) == 1 else 0,
    }


async def transaction_first_run(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        task = asyncio.create_task(first_op(conn, "fetchval"))
        await asyncio.sleep(SETTLE_S)
        started = time.perf_counter()
        try:
            async with conn.transaction():
                pass
            record = {"kind": "ok", "value": "committed", "us": round(us(started), 1)}
        except Exception as exc:                                      # noqa: BLE001
            record = {"kind": "error", "us": round(us(started), 2), "error": describe(exc)}
        await task
        after = await conn.fetchval("SELECT 1")
        return {"second_record": record, "next_query": after}
    finally:
        await conn.close()


async def transaction_cell(cluster: "pgprobe.Cluster") -> dict:
    runs = [await transaction_first_run(cluster) for _ in range(RUNS)]
    shapes = {(run["second_record"]["kind"], run["next_query"]) for run in runs}
    errors = [run["second_record"]["error"] for run in runs
              if run["second_record"]["kind"] == "error"]
    us_values = [run["second_record"]["us"] for run in runs]
    classes = sorted({error["class"] for error in errors})
    messages = sorted({error["message"] for error in errors})
    return {
        "first": "fetchval", "second": "transaction",
        "second_kind": runs[0]["second_record"]["kind"],
        "error_class": classes[0] if len(classes) == 1 else classes,
        "error_message": messages[0] if len(messages) == 1 else messages,
        "error_sqlstate": "None",
        "second_us": summarise(us_values),
        "first_ok": True,
        "next_query": runs[0]["next_query"],
        "runs": RUNS,
        "identical_runs": RUNS if len(shapes) == 1 else 0,
    }


async def hits_run(cluster: "pgprobe.Cluster") -> dict:
    conn = await asyncpg.connect(cluster.uri())
    try:
        await conn.execute("DROP TABLE IF EXISTS hits")
        await conn.execute("CREATE TABLE hits (id serial PRIMARY KEY, tag text)")
        size = 5

        async def worker(index: int) -> str:
            try:
                await conn.fetchval(
                    "INSERT INTO hits (tag) SELECT $1 FROM (SELECT pg_sleep(0.2)) AS s "
                    "RETURNING id", f"task-{index}")
                return "ok"
            except Exception as exc:                                  # noqa: BLE001
                return type(exc).__name__

        results = await asyncio.gather(*[worker(i) for i in range(size)])
        rows = await conn.fetchval("SELECT count(*) FROM hits")
        return {"gather": size, "rows_reached": rows,
                "ok": results.count("ok"), "interface": results.count("InterfaceError")}
    finally:
        await conn.close()


async def simple_select_us(conn: "asyncpg.Connection", calls: int = 30) -> list[float]:
    samples = []
    for _ in range(calls):
        started = time.perf_counter()
        await conn.fetchval("SELECT 1")
        samples.append(us(started))
    return samples


async def main() -> None:
    cells: dict = {}
    with pgprobe.Cluster("collision") as cluster:
        conn = await asyncpg.connect(cluster.uri())
        roundtrip = summarise(await simple_select_us(conn))
        await conn.close()

        for size in GATHER_SIZES:
            cell = await gather_cell(cluster, size)
            cells[f"gather{size}"] = cell
            print(f"gather{size}: ok={cell['ok_count']} err={cell['error_count']} "
                  f"winner={cell['winner']} err_us={cell['error_us']['median']} "
                  f"msg={cell['error_message']}")

        for first, second in (("fetchval", "fetchval"), ("execute", "fetchval"),
                              ("fetch", "fetchval"), ("fetchrow", "fetchval"),
                              ("executemany", "fetchval"), ("fetchval", "execute"),
                              ("fetchval", "fetch"), ("fetchval", "fetchrow"),
                              ("fetchval", "executemany")):
            key = f"{first}_then_{second}"
            cell = await call_form_cell(cluster, first, second)
            cells[key] = cell
            print(f"{key}: kind={cell['second_kind']} {cell['error_class']} "
                  f"{cell['second_us']['median']} us")

        for key, maker in (("cursor_first", cursor_cell), ("transaction_begin", transaction_cell)):
            cell = await maker(cluster)
            cells[key] = cell
            print(f"{key}: kind={cell['second_kind']} {cell['error_class']} "
                  f"{cell['second_us']['median']} us")

        hits = [await hits_run(cluster) for _ in range(RUNS)]
        payload = {
            "meta": {"cells": len(cells), "runs_each": RUNS, "sleep_s": SLEEP_S,
                     "gather_sizes": list(GATHER_SIZES), "settle_s": SETTLE_S,
                     "roundtrip_us": roundtrip,
                     "hits_runs": RUNS},
            "cells": cells,
            "hits": {"gather": hits[0]["gather"], "rows_reached": hits[0]["rows_reached"],
                     "ok": hits[0]["ok"], "interface": hits[0]["interface"],
                     "rows_every_run": all(hit["rows_reached"] == hits[0]["rows_reached"]
                                           for hit in hits)},
        }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"saved {OUT} cells={len(cells)} roundtrip_us={roundtrip['median']} "
          f"hits_rows={payload['hits']['rows_reached']}")


if __name__ == "__main__":
    asyncio.run(main())
