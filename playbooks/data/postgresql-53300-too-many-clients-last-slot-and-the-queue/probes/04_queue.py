"""The queue behind the pool: what a caller sees when it gives up before the server does.

Case A: a two-connection pool, eight tasks, each query 150 ms, and a 250 ms acquire timeout.
Case B: one connection with a 250 ms command_timeout facing a one-second query: the same
TimeoutError name, but the request has already reached a backend.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "04_queue.json"
RUNS = 5
MAX_CONNECTIONS = 16
SUPERUSER_RESERVED = 2


def describe(exc: BaseException) -> dict:
    return {"class": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
            "message": str(exc).strip().splitlines()[0] if str(exc).strip() else ""}


async def case_acquire(dsn: str) -> dict:
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2, timeout=10)
    admin = await asyncpg.connect(dsn)
    await admin.execute("CREATE TABLE IF NOT EXISTS reached (task int, at timestamptz default clock_timestamp())")
    await admin.execute("TRUNCATE reached")
    waits: list[float] = []
    ok = 0
    timeouts: list[dict] = []
    other: list[dict] = []

    async def task(index: int) -> None:
        nonlocal ok
        started = time.perf_counter()
        try:
            async with pool.acquire(timeout=0.25) as conn:
                waits.append((time.perf_counter() - started) * 1000.0)
                await conn.execute("INSERT INTO reached(task) VALUES ($1)", index)
                await conn.fetchval("SELECT pg_sleep($1)", 0.15)
            ok += 1
        except Exception as exc:  # noqa: BLE001
            waited = (time.perf_counter() - started) * 1000.0
            item = {"task": index, "waited_ms": round(waited, 2), **describe(exc)}
            if isinstance(exc, TimeoutError):
                timeouts.append(item)
            else:
                other.append(item)

    started = time.perf_counter()
    await asyncio.gather(*(task(i) for i in range(8)))
    makespan = (time.perf_counter() - started) * 1000.0
    reached = await admin.fetchval("SELECT count(*) FROM reached")
    pool_peak = pool.get_size()
    # The pool still works once the burst is over.
    followup = await pool.fetchval("SELECT 1")
    await admin.close()
    await pool.close()
    return {"ok": ok, "timeouts": len(timeouts), "other_failures": other,
            "timeout_ms": pgprobe.summarise([item["waited_ms"] for item in timeouts])
            if timeouts else None,
            "timeout_classes": sorted({item["class"] for item in timeouts}),
            "timeout_messages": sorted({item["message"] for item in timeouts}),
            "timeout_sqlstates": sorted({str(item["sqlstate"]) for item in timeouts}),
            "wait_ms": pgprobe.summarise(waits) if waits else None,
            "reached_rows": int(reached), "makespan_ms": round(makespan, 2),
            "pool_peak": pool_peak, "followup_ok": followup == 1}


async def case_command(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn, command_timeout=0.25)
    pid_before = await conn.fetchval("SELECT pg_backend_pid()")
    started = time.perf_counter()
    error: dict | None = None
    try:
        await conn.fetchval("SELECT pg_sleep(1)")
    except Exception as exc:  # noqa: BLE001
        error = {**describe(exc), "ms": round((time.perf_counter() - started) * 1000.0, 2)}
    same_conn: dict
    try:
        value = await conn.fetchval("SELECT 1")
        pid_after_same = await conn.fetchval("SELECT pg_backend_pid()")
        same_conn = {"ok": value == 1, "same_pid": pid_after_same == pid_before,
                     "pid": pid_after_same}
    except Exception as exc:  # noqa: BLE001
        same_conn = {"ok": False, **describe(exc)}
    # Does a fresh connection get a new backend, and is the old backend gone?
    fresh = await asyncpg.connect(dsn, command_timeout=0.25)
    fresh_pid = await fresh.fetchval("SELECT pg_backend_pid()")
    fresh_ok = await fresh.fetchval("SELECT 1")
    await fresh.close()
    try:
        await conn.close()
    except Exception:  # noqa: BLE001
        pass
    return {"error": error, "same_connection": same_conn, "pid_before": pid_before,
            "fresh_pid": fresh_pid, "fresh_ok": fresh_ok == 1}


async def main() -> None:
    settings = {"max_connections": MAX_CONNECTIONS,
                "superuser_reserved_connections": SUPERUSER_RESERVED,
                "reserved_connections": 0}
    with pgprobe.Cluster("queue", settings) as cluster:
        cluster.psql("CREATE ROLE app LOGIN")
        cluster.psql("CREATE DATABASE appdb OWNER app")
        dsn = cluster.uri(user="app", database="appdb")
        await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)

        acquire_runs = []
        for _ in range(RUNS):
            acquire_runs.append(await case_acquire(dsn))
            await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
        command_runs = []
        for _ in range(RUNS):
            command_runs.append(await case_command(dsn))
            await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)

        payload = {
            "config": {"max_connections": MAX_CONNECTIONS,
                       "superuser_reserved_connections": SUPERUSER_RESERVED,
                       "pool_max_size": 2, "tasks": 8, "query_sleep_s": 0.15,
                       "acquire_timeout_s": 0.25, "command_timeout_s": 0.25,
                       "command_sleep_s": 1.0},
            "runs_each": RUNS,
            "acquire_timeout": {
                "runs": acquire_runs,
                "ok": pgprobe.summarise([run["ok"] for run in acquire_runs]),
                "timeouts": pgprobe.summarise([run["timeouts"] for run in acquire_runs]),
                "reached_rows": pgprobe.summarise([run["reached_rows"] for run in acquire_runs]),
                "timeout_ms": pgprobe.summarise(
                    [run["timeout_ms"]["median"] if run["timeout_ms"] else 0
                     for run in acquire_runs]),
                "timeout_classes": acquire_runs[0]["timeout_classes"],
                "timeout_messages": acquire_runs[0]["timeout_messages"],
                "timeout_sqlstates": acquire_runs[0]["timeout_sqlstates"],
                "makespan_ms": pgprobe.summarise([run["makespan_ms"] for run in acquire_runs]),
                "followup_ok": all(run["followup_ok"] for run in acquire_runs),
                "pool_peak": acquire_runs[0]["pool_peak"],
                "stable": len({json.dumps([r["ok"], r["timeouts"], r["reached_rows"]])
                               for r in acquire_runs}) == 1,
            },
            "command_timeout": {
                "runs": command_runs,
                "error_class": command_runs[0]["error"]["class"],
                "error_message": command_runs[0]["error"]["message"],
                "error_sqlstate": command_runs[0]["error"]["sqlstate"],
                "error_ms": pgprobe.summarise([run["error"]["ms"] for run in command_runs]),
                "same_connection": command_runs[0]["same_connection"],
                "fresh_ok": all(run["fresh_ok"] for run in command_runs),
                "stable": len({json.dumps([run["error"]["class"],
                                           run["same_connection"].get("ok")])
                               for run in command_runs}) == 1,
            },
        }
        pgprobe.write_result("04_queue.json", payload)
        print(json.dumps({k: v for k, v in payload.items() if k != "runs_each"}, indent=1)[:3500])


if __name__ == "__main__":
    asyncio.run(main())
