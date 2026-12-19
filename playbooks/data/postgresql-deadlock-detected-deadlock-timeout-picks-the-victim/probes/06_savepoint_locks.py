"""The savepoint rule measured: ROLLBACK TO SAVEPOINT releases what was locked after the
savepoint and keeps what was locked before it.

Session a: BEGIN; UPDATE id 1; SAVEPOINT sp; UPDATE id 3 (a lock taken after the savepoint);
then it asks for id 2 and blocks. Session b takes id 2 and then waits on id 1. A third
connection c probes with SELECT ... FOR UPDATE NOWAIT:

    while both wait             id 3 is locked (55P03) -- a took it after the savepoint
    ROLLBACK TO SAVEPOINT sp    id 3 is free again, balance back to 100; id 1 is still locked
                                (55P03) and b is still blocked
    ROLLBACK (the whole tx)     b's waiting UPDATE completes; after b commits, id 1 is free

Five runs on a private PostgreSQL 16.2 cluster (pgdata/savepoint_locks), stopped on exit.
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "06_savepoint_locks.json"
RUNS = 5
GAP_S = 0.1                 # b closes the cycle this long after a went to sleep
PROBE_AT_S = 0.2            # the third connection looks this long after b's statement
BALANCE = 100


def describe(exc: BaseException) -> dict:
    message = getattr(exc, "message", None) or str(exc).strip().splitlines()[0]
    return {"class": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
            "message": message}


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 1)


async def settle(task: asyncio.Task, t0: float) -> dict:
    try:
        await task
        return {"ok": True, "at_ms": ms(t0)}
    except Exception as exc:  # noqa: BLE001 - the refusal is the measurement
        return {"ok": False, **describe(exc), "at_ms": ms(t0)}


async def quiet_rollback(conn: asyncpg.Connection) -> None:
    try:
        await conn.execute("ROLLBACK")
    except Exception:  # noqa: BLE001 - already rolled back or closed
        pass


async def reset_accounts(admin: asyncpg.Connection) -> None:
    await admin.execute("TRUNCATE accounts")
    rows = ",".join(f"({i},{BALANCE})" for i in range(1, 4))
    await admin.execute(f"INSERT INTO accounts VALUES {rows}")


async def balances(admin: asyncpg.Connection) -> list[int]:
    return [r["balance"] for r in await admin.fetch(
        "SELECT balance FROM accounts ORDER BY id")]


async def nowait_probe(conn: asyncpg.Connection, row: int) -> dict:
    """SELECT ... FOR UPDATE NOWAIT on one row from the third connection (autocommit)."""
    try:
        value = await conn.fetchval(
            "SELECT balance FROM accounts WHERE id = $1 FOR UPDATE NOWAIT", row)
        return {"ok": True, "sqlstate": None, "balance": value}
    except Exception as exc:  # noqa: BLE001 - 55P03 is the answer we are reading
        return {"ok": False, **describe(exc), "balance": None}


async def cell_once(cluster, admin) -> dict:
    await reset_accounts(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    c = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await a.execute("SAVEPOINT sp")
        await a.execute("UPDATE accounts SET balance = balance + 1 WHERE id = 3")
        await b.execute("BEGIN")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
        await asyncio.sleep(GAP_S)
        t1 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        await asyncio.sleep(PROBE_AT_S)
        while_waiting = {"id3": await nowait_probe(c, 3), "b_blocked": not task_b.done()}
        a_out = await settle(task_a, t0)
        victim = "a" if not a_out["ok"] else "b"
        try:
            await a.execute("SELECT 1")
            after_error = {"ok": True, "sqlstate": None}
        except Exception as exc:  # noqa: BLE001 - 25P02 is the expected answer
            after_error = {"ok": False, **describe(exc)}
        await a.execute("ROLLBACK TO SAVEPOINT sp")
        await asyncio.sleep(PROBE_AT_S)
        after_rollback_to_savepoint = {
            "id3": await nowait_probe(c, 3),
            "id1": await nowait_probe(c, 1),
            "b_blocked": not task_b.done(),
        }
        await a.execute("ROLLBACK")
        b_out = await settle(task_b, t1)
        await b.execute("COMMIT")
        after_commit = {"id1": await nowait_probe(c, 1)}
        return {"victim": victim, "a": a_out, "b": b_out,
                "select_after_error": after_error,
                "while_waiting": while_waiting,
                "after_rollback_to_savepoint": after_rollback_to_savepoint,
                "after_commit": after_commit,
                "b_unblocked_ms": round(b_out["at_ms"] - (t1 - t0) * 1000.0, 1),
                "balances": await balances(admin)}
    finally:
        await quiet_rollback(a)
        await quiet_rollback(b)
        await a.close()
        await b.close()
        await c.close()


def summarise(runs: list[dict]) -> dict:
    return {
        "victims": sorted({run["victim"] for run in runs}),
        "sqlstates": sorted({run["a"].get("sqlstate") for run in runs if not run["a"]["ok"]}),
        "messages": sorted({run["a"].get("message") for run in runs if not run["a"]["ok"]}),
        "after_error_sqlstates": sorted({run["select_after_error"]["sqlstate"]
                                         for run in runs
                                         if run["select_after_error"].get("sqlstate")}),
        "while_waiting_id3_ok": [run["while_waiting"]["id3"]["ok"] for run in runs],
        "while_waiting_id3_sqlstates": sorted({run["while_waiting"]["id3"].get("sqlstate")
                                               for run in runs}),
        "while_waiting_b_blocked": [run["while_waiting"]["b_blocked"] for run in runs],
        "rollback_to_savepoint_id3_ok": [run["after_rollback_to_savepoint"]["id3"]["ok"]
                                         for run in runs],
        "rollback_to_savepoint_id3_balance": sorted(
            {run["after_rollback_to_savepoint"]["id3"].get("balance") for run in runs}),
        "rollback_to_savepoint_id1_sqlstates": sorted(
            {run["after_rollback_to_savepoint"]["id1"].get("sqlstate") for run in runs}),
        "rollback_to_savepoint_b_blocked": [run["after_rollback_to_savepoint"]["b_blocked"]
                                            for run in runs],
        "b_after": [run["b"]["ok"] for run in runs],
        "after_commit_id1_ok": [run["after_commit"]["id1"]["ok"] for run in runs],
        "after_commit_id1_balance": sorted({run["after_commit"]["id1"].get("balance")
                                            for run in runs}),
        "balances": sorted({tuple(run["balances"]) for run in runs}),
        "latency_ms": pgprobe.summarise([run["a"]["at_ms"] for run in runs]),
        "b_unblocked_ms": pgprobe.summarise([run["b_unblocked_ms"] for run in runs]),
    }


async def main_async() -> dict:
    report: dict = {"runs_each": RUNS, "gap_ms": round(GAP_S * 1000),
                    "probe_at_ms": round(PROBE_AT_S * 1000), "cells": {}}
    with pgprobe.Cluster("savepoint_locks") as cluster:
        admin = await asyncpg.connect(cluster.uri())
        try:
            await admin.execute("CREATE TABLE accounts (id int PRIMARY KEY, "
                                "balance int NOT NULL)")
            report["server_version"] = await admin.fetchval("SHOW server_version")
            runs = []
            for index in range(1, RUNS + 1):
                record = await cell_once(cluster, admin)
                record["run"] = index
                runs.append(record)
            report["cells"]["savepoint_locks"] = {"runs": runs, "summary": summarise(runs)}
            print("savepoint_locks", json.dumps(report["cells"]["savepoint_locks"]["summary"])[:400])
            await admin.close()
        finally:
            pass
    return report


def main() -> None:
    started = time.perf_counter()
    report = asyncio.run(main_async())
    report["elapsed_s"] = round(time.perf_counter() - started, 1)
    pgprobe.write_result("06_savepoint_locks.json", report)
    print(f"wrote {OUT.name}: {report['elapsed_s']} s")


if __name__ == "__main__":
    main()
