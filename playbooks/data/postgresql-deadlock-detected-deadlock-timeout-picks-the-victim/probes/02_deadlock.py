"""The deadlock matrix: which transaction is aborted, after how long, and with what text.

Every cell runs on a fresh table (three rows: ids 1, 2, 3) against a private PostgreSQL 16.2
cluster on loopback, five times. The two blocking statements are sent by asyncio tasks on
separate connections; the time each one settles is measured from the moment the first of
them was sent (t0) and from the moment the second was sent (t1).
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
sys.path.insert(0, str(ROOT / "sandbox"))

import asyncpg  # noqa: E402
import lockguard  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "02_deadlock.json"
RUNS = 5
GAP_S = 0.1           # the second waiter starts this long after the first
BALANCE = 100


def describe(exc: BaseException) -> dict:
    message = getattr(exc, "message", None) or str(exc).strip().splitlines()[0]
    return {
        "class": type(exc).__name__,
        "sqlstate": getattr(exc, "sqlstate", None),
        "message": message,
        "detail": getattr(exc, "detail", None),
        "hint": getattr(exc, "hint", None),
        "context": getattr(exc, "context", None),
    }


def ms(t0: float) -> float:
    return round((time.perf_counter() - t0) * 1000.0, 1)


async def settle(task: asyncio.Task, t0: float) -> dict:
    try:
        await task
        return {"ok": True, "at_ms": ms(t0)}
    except Exception as exc:  # noqa: BLE001 - the refusal is the measurement
        return {"ok": False, **describe(exc), "at_ms": ms(t0)}


async def reset(admin: asyncpg.Connection, rows: int = 3) -> None:
    await admin.execute("TRUNCATE accounts")
    values = ",".join(f"({i},{BALANCE})" for i in range(1, rows + 1))
    await admin.execute(f"INSERT INTO accounts VALUES {values}")


async def balances(admin: asyncpg.Connection) -> list[int]:
    return [r["balance"] for r in await admin.fetch("SELECT balance FROM accounts ORDER BY id")]


async def quiet_rollback(conn: asyncpg.Connection) -> None:
    try:
        await conn.execute("ROLLBACK")
    except Exception:  # noqa: BLE001 - already rolled back or closed
        pass


async def wait_snapshot(admin: asyncpg.Connection, conns: dict) -> dict:
    """What pg_stat_activity and pg_locks say about the two waiters while the cycle is open."""
    pids = [conn.get_server_pid() for conn in conns.values()]
    activity = await admin.fetch(
        "SELECT pid, wait_event_type, wait_event, pg_blocking_pids(pid) AS blockers, "
        "cardinality(pg_blocking_pids(pid)) AS n FROM pg_stat_activity "
        "WHERE pid = ANY($1::int[]) ORDER BY pid", pids)
    locks = await admin.fetch(
        "SELECT pid, locktype, mode, granted, relation::regclass::text AS relation, "
        "page, tuple, transactionid::text AS xid, virtualxid FROM pg_locks "
        "WHERE pid = ANY($1::int[]) AND NOT granted ORDER BY pid", pids)
    by_pid = {pid: name for name, pid in zip(conns, pids)}
    return {
        "activity": [{"who": by_pid.get(row["pid"]), "pid": row["pid"],
                      "wait_event_type": row["wait_event_type"], "wait_event": row["wait_event"],
                      "blockers": list(row["blockers"]), "blocker_count": row["n"]}
                     for row in activity],
        "waiting_locks": [{"who": by_pid.get(row["pid"]), "pid": row["pid"],
                           "locktype": row["locktype"], "mode": row["mode"],
                           "relation": row["relation"], "page": row["page"],
                           "tuple": row["tuple"], "xid": row["xid"],
                           "virtualxid": row["virtualxid"]}
                          for row in locks],
    }


async def deadlock_pair(cluster, admin, *, gap: float = GAP_S, deadlock_timeout_ms: int | None = None,
                        snapshot: bool = False) -> dict:
    """a: UPDATE 1 then 2; b: UPDATE 2 then 1. One of them is aborted with 40P01."""
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        if deadlock_timeout_ms is not None:
            for conn in (a, b):
                await conn.execute(f"SET deadlock_timeout = '{deadlock_timeout_ms}ms'")
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
        await asyncio.sleep(gap)
        t1 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        snap = None
        if snapshot:
            await asyncio.sleep(0.25)
            snap = await wait_snapshot(admin, {"a": a, "b": b})
        a_out, b_out = await asyncio.gather(settle(task_a, t0), settle(task_b, t0))
        victim_conn = a if not a_out["ok"] else b
        aborted = None
        try:
            await victim_conn.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001 - 25P02 is the expected answer
            aborted = {"sqlstate": getattr(exc, "sqlstate", None), "message": str(exc).strip()}
        await quiet_rollback(a)
        await quiet_rollback(b)
        record = {
            "a": a_out, "b": b_out,
            "victim": "a" if not a_out["ok"] else ("b" if not b_out["ok"] else None),
            "victim_after_error": aborted,
            "cycle_ms": (round(((a_out if not a_out["ok"] else b_out)["at_ms"]) - (t1 - t0) * 1000.0, 1)),
            "balances_after_rollback": await balances(admin),
        }
        if snap is not None:
            record["snapshot"] = snap
        if deadlock_timeout_ms is not None:
            record["deadlock_timeout"] = await _show(a, "deadlock_timeout")
        return record
    finally:
        await a.close()
        await b.close()


async def _show(conn, name: str) -> str:
    return await conn.fetchval(f"SHOW {name}")


# --------------------------------------------------------------------------- cells

async def cell_opposite_update(cluster, admin) -> dict:
    record = await deadlock_pair(cluster, admin, snapshot=True)
    record["deadlock_timeout"] = "1s"
    return record


async def cell_ordered_control(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("BEGIN")
        t0 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        await asyncio.sleep(0.4)
        t_commit = ms(t0)
        await a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        await a.execute("COMMIT")
        b_out = await settle(task_b, t0)
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        await b.execute("COMMIT")
        return {"b": b_out, "commit_at_ms": t_commit, "balances": await balances(admin)}
    finally:
        await quiet_rollback(a)
        await quiet_rollback(b)
        await a.close()
        await b.close()


async def cell_for_update(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.fetch("SELECT id FROM accounts WHERE id = 1 FOR UPDATE")
        await b.fetch("SELECT id FROM accounts WHERE id = 2 FOR UPDATE")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(a.fetch("SELECT id FROM accounts WHERE id = 2 FOR UPDATE"))
        await asyncio.sleep(GAP_S)
        t1 = time.perf_counter()
        task_b = asyncio.create_task(b.fetch("SELECT id FROM accounts WHERE id = 1 FOR UPDATE"))
        a_out, b_out = await asyncio.gather(settle(task_a, t0), settle(task_b, t0))
        victim = "a" if not a_out["ok"] else ("b" if not b_out["ok"] else None)
        error = a_out if not a_out["ok"] else b_out
        await quiet_rollback(a)
        await quiet_rollback(b)
        return {"a": a_out, "b": b_out, "victim": victim,
                "cycle_ms": round(error["at_ms"] - (t1 - t0) * 1000.0, 1)}
    finally:
        await a.close()
        await b.close()


async def cell_advisory_xact(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("SELECT pg_advisory_xact_lock(101)")
        await b.execute("SELECT pg_advisory_xact_lock(202)")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(a.execute("SELECT pg_advisory_xact_lock(202)"))
        await asyncio.sleep(GAP_S)
        t1 = time.perf_counter()
        task_b = asyncio.create_task(b.execute("SELECT pg_advisory_xact_lock(101)"))
        a_out, b_out = await asyncio.gather(settle(task_a, t0), settle(task_b, t0))
        victim = "a" if not a_out["ok"] else ("b" if not b_out["ok"] else None)
        error = a_out if not a_out["ok"] else b_out
        await quiet_rollback(a)
        await quiet_rollback(b)
        return {"a": a_out, "b": b_out, "victim": victim,
                "cycle_ms": round(error["at_ms"] - (t1 - t0) * 1000.0, 1)}
    finally:
        await a.close()
        await b.close()


async def cell_three_ring(cluster, admin) -> dict:
    """a: 1 then 2, b: 2 then 3, c: 3 then 1 -- a ring of three. After the victim is aborted,
    the next connection's statement completes but its transaction still holds the lock the
    last waiter needs, so each finished connection is rolled back as soon as its task settles.
    """
    await reset(admin)
    conns = {name: await asyncpg.connect(cluster.uri()) for name in ("a", "b", "c")}
    a, b, c = conns["a"], conns["b"], conns["c"]
    box: dict = {}
    released: set = set()
    tasks: dict = {}
    try:
        for conn in conns.values():
            await conn.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 2")
        await c.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 3")

        async def timed(name: str, coro, t0: float) -> None:
            try:
                await coro
                box[name] = {"ok": True, "at_ms": ms(t0)}
            except Exception as exc:  # noqa: BLE001
                box[name] = {"ok": False, **describe(exc), "at_ms": ms(t0)}

        t0 = time.perf_counter()
        tasks["a"] = asyncio.create_task(timed(
            "a", a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"), t0))
        await asyncio.sleep(0.05)
        tasks["b"] = asyncio.create_task(timed(
            "b", b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 3"), t0))
        await asyncio.sleep(0.05)
        t1 = time.perf_counter()
        tasks["c"] = asyncio.create_task(timed(
            "c", c.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 1"), t0))
        pending = set(tasks.values())
        deadline = time.monotonic() + 15
        while pending:
            done, pending = await asyncio.wait(pending, timeout=5,
                                               return_when=asyncio.FIRST_COMPLETED)
            if not done:
                raise TimeoutError("three_ring did not settle")
            for name in ("a", "b", "c"):
                if name in box and name not in released and box[name]["ok"]:
                    await quiet_rollback(conns[name])       # release the lock the next waiter needs
                    released.add(name)
            if time.monotonic() > deadline:
                raise TimeoutError("three_ring deadline")
        result = {name: box[name] for name in ("a", "b", "c")}
        victims = [name for name in ("a", "b", "c") if not result[name]["ok"]]
        victim = victims[0] if victims else None
        await asyncio.gather(*(quiet_rollback(conn) for conn in conns.values()))
        return {"a": result["a"], "b": result["b"], "c": result["c"], "victim": victim,
                "victims": victims,
                "cycle_ms": round(result[victim]["at_ms"] - (t1 - t0) * 1000.0, 1)
                if victim else None}
    finally:
        for conn in conns.values():
            await conn.close()


async def cell_simultaneous(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        a_out, b_out = await asyncio.gather(settle(task_a, t0), settle(task_b, t0))
        victim = "a" if not a_out["ok"] else ("b" if not b_out["ok"] else None)
        await quiet_rollback(a)
        await quiet_rollback(b)
        return {"a": a_out, "b": b_out, "victim": victim}
    finally:
        await a.close()
        await b.close()


async def cell_no_cycle_control(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("BEGIN")
        t0 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        await asyncio.sleep(1.5)                     # longer than deadlock_timeout (1 s)
        await a.execute("COMMIT")
        b_out = await settle(task_b, t0)
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        await b.execute("COMMIT")
        return {"b": b_out, "hold_ms": 1500, "balances": await balances(admin)}
    finally:
        await quiet_rollback(a)
        await quiet_rollback(b)
        await a.close()
        await b.close()


async def cell_timeout_scaling(cluster, admin, deadlock_timeout_ms: int) -> dict:
    return await deadlock_pair(cluster, admin, gap=0.01, deadlock_timeout_ms=deadlock_timeout_ms)


async def cell_short_timeout_flip(cluster, admin) -> dict:
    """deadlock_timeout 50 ms, but the second waiter arrives 100 ms later than the first."""
    return await deadlock_pair(cluster, admin, gap=0.1, deadlock_timeout_ms=50)


async def cell_lock_timeout(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        await b.execute("SET LOCAL lock_timeout = '200ms'")
        t0 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        await asyncio.sleep(GAP_S)
        t1 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
        b_out = await settle(task_b, t0)
        aborted = None
        try:
            await b.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001 - 25P02 is the expected answer
            aborted = {"sqlstate": getattr(exc, "sqlstate", None), "message": str(exc).strip()}
        await b.execute("ROLLBACK")                  # the client gives up and releases its locks
        a_out = await settle(task_a, t0)
        await quiet_rollback(a)
        return {"a": a_out, "b": b_out, "b_after_error": aborted,
                "a_unblocked_ms": round(a_out["at_ms"] - (t1 - t0) * 1000.0, 1),
                "balances_after_rollback": await balances(admin)}
    finally:
        await a.close()
        await b.close()


async def cell_nowait(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        t0 = time.perf_counter()
        try:
            await b.fetch("SELECT id FROM accounts WHERE id = 1 FOR UPDATE NOWAIT")
            out = {"ok": True, "at_ms": ms(t0)}
        except Exception as exc:  # noqa: BLE001
            out = {"ok": False, **describe(exc), "at_ms": ms(t0)}
        aborted = None
        try:
            await b.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001
            aborted = {"sqlstate": getattr(exc, "sqlstate", None), "message": str(exc).strip()}
        await quiet_rollback(b)
        await quiet_rollback(a)
        return {"b": out, "b_after_error": aborted}
    finally:
        await a.close()
        await b.close()


async def cell_skip_locked(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("BEGIN")
        t0 = time.perf_counter()
        rows = await b.fetch("SELECT id FROM accounts ORDER BY id FOR UPDATE SKIP LOCKED")
        out = {"ids": [row["id"] for row in rows], "at_ms": ms(t0)}
        await quiet_rollback(b)
        await quiet_rollback(a)
        return {"b": out}
    finally:
        await a.close()
        await b.close()


async def cell_statement_timeout(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await b.execute("BEGIN")
        await b.execute("SET LOCAL statement_timeout = '300ms'")
        t0 = time.perf_counter()
        try:
            await b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            out = {"ok": True, "at_ms": ms(t0)}
        except Exception as exc:  # noqa: BLE001
            out = {"ok": False, **describe(exc), "at_ms": ms(t0)}
        aborted = None
        try:
            await b.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001
            aborted = {"sqlstate": getattr(exc, "sqlstate", None), "message": str(exc).strip()}
        await quiet_rollback(b)
        await quiet_rollback(a)
        return {"b": out, "b_after_error": aborted}
    finally:
        await a.close()
        await b.close()


async def cell_serialization_rr(cluster, admin) -> dict:
    await reset(admin)
    r1 = await asyncpg.connect(cluster.uri())
    r2 = await asyncpg.connect(cluster.uri())
    try:
        await r1.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        await r2.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        seen = await r2.fetchval("SELECT balance FROM accounts WHERE id = 1")
        await r1.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        t0 = time.perf_counter()
        task = asyncio.create_task(
            r2.execute("UPDATE accounts SET balance = balance + 5 WHERE id = 1"))
        await asyncio.sleep(0.3)
        await r1.execute("COMMIT")
        out = await settle(task, t0)
        await quiet_rollback(r2)
        return {"r2": out, "r2_snapshot_balance": seen, "commit_at_ms": 300}
    finally:
        await r1.close()
        await r2.close()


async def cell_read_committed_control(cluster, admin) -> dict:
    await reset(admin)
    r1 = await asyncpg.connect(cluster.uri())
    r2 = await asyncpg.connect(cluster.uri())
    try:
        await r1.execute("BEGIN")
        await r2.execute("BEGIN")
        await r2.fetchval("SELECT balance FROM accounts WHERE id = 1")
        await r1.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        t0 = time.perf_counter()
        task = asyncio.create_task(
            r2.execute("UPDATE accounts SET balance = balance + 5 WHERE id = 1"))
        await asyncio.sleep(0.3)
        await r1.execute("COMMIT")
        out = await settle(task, t0)
        await r2.execute("COMMIT")
        return {"r2": out, "balances": await balances(admin)}
    finally:
        await r1.close()
        await r2.close()


async def cell_savepoint_recovery(cluster, admin) -> dict:
    """a wraps its second UPDATE in a SAVEPOINT. The 40P01 inside the savepoint puts the
    transaction in the aborted state until ROLLBACK TO SAVEPOINT (the next statement answers
    25P02); after that the outer transaction is usable again and still holds its first lock."""
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await a.execute("SAVEPOINT sp")
        await b.execute("BEGIN")
        await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
        await asyncio.sleep(GAP_S)
        t1 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
        a_out = await settle(task_a, t0)
        steps: dict = {"victim": "a" if not a_out["ok"] else "b"}
        try:
            await a.execute("SELECT 1")
            steps["select_after_error"] = {"ok": True}
        except Exception as exc:  # noqa: BLE001
            steps["select_after_error"] = {"ok": False, "sqlstate": getattr(exc, "sqlstate", None),
                                            "message": str(exc).strip()}
        await a.execute("ROLLBACK TO SAVEPOINT sp")
        steps["rollback_to_savepoint"] = True
        await asyncio.sleep(0.3)
        steps["b_still_blocked_after_savepoint_rollback"] = not task_b.done()
        await a.execute("ROLLBACK")
        steps["outer_rollback"] = True
        b_out = await settle(task_b, t1)
        steps["b_unblocked_ms"] = round(b_out["at_ms"] - (t1 - t0) * 1000.0, 1)
        await b.execute("COMMIT")
        steps["b_commit"] = True
        steps["balances"] = await balances(admin)
        return {"a": a_out, "b": b_out, **steps}
    finally:
        await quiet_rollback(a)
        await quiet_rollback(b)
        await a.close()
        await b.close()


async def cell_retry_pair(cluster, admin) -> dict:
    await reset(admin)
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())

    async def body_a(conn):
        await conn.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        await asyncio.sleep(GAP_S)
        await conn.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        return "a committed"

    async def body_b(conn):
        await conn.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
        await asyncio.sleep(GAP_S)
        await conn.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
        return "b committed"

    try:
        t0 = time.perf_counter()
        (result_a, report_a), (result_b, report_b) = await asyncio.gather(
            lockguard.retry_transaction(a, body_a, max_attempts=4, base_delay=0.05,
                                        jitter=0.0, cap=0.2),
            lockguard.retry_transaction(b, body_b, max_attempts=4, base_delay=0.05,
                                        jitter=0.0, cap=0.2))
        return {"a": {"result": result_a, **report_a.as_dict()},
                "b": {"result": result_b, **report_b.as_dict()},
                "wall_ms": ms(t0), "balances": await balances(admin)}
    finally:
        await a.close()
        await b.close()


CELLS = [
    ("opposite_update", cell_opposite_update),
    ("ordered_control", cell_ordered_control),
    ("for_update", cell_for_update),
    ("advisory_xact", cell_advisory_xact),
    ("three_ring", cell_three_ring),
    ("simultaneous", cell_simultaneous),
    ("no_cycle_control", cell_no_cycle_control),
    ("timeout_50ms", lambda c, a: cell_timeout_scaling(c, a, 50)),
    ("timeout_200ms", lambda c, a: cell_timeout_scaling(c, a, 200)),
    ("timeout_1000ms", lambda c, a: cell_timeout_scaling(c, a, 1000)),
    ("short_timeout_flip", cell_short_timeout_flip),
    ("lock_timeout", cell_lock_timeout),
    ("nowait", cell_nowait),
    ("skip_locked", cell_skip_locked),
    ("statement_timeout", cell_statement_timeout),
    ("serialization_rr", cell_serialization_rr),
    ("read_committed_control", cell_read_committed_control),
    ("savepoint_recovery", cell_savepoint_recovery),
    ("retry_pair", cell_retry_pair),
]


def summarise_deadlock(runs: list[dict]) -> dict:
    victims = {"a": 0, "b": 0, "c": 0}
    for run in runs:
        victims[run["victim"]] = victims.get(run["victim"], 0) + 1
    errors = [(run["a"] if not run["a"]["ok"] else run["b"]) for run in runs]
    return {
        "victims": victims,
        "sqlstates": sorted({e["sqlstate"] for e in errors if e.get("sqlstate")}),
        "messages": sorted({e["message"] for e in errors}),
        "classes": sorted({e["class"] for e in errors}),
        "detail_lines": sorted({len((e.get("detail") or "").splitlines()) for e in errors}),
        "latency_ms": pgprobe.summarise([run["a"]["at_ms"] if not run["a"]["ok"]
                                         else run["b"]["at_ms"] for run in runs]),
    }


def summarise(name: str, runs: list[dict]) -> dict:
    if name in ("opposite_update", "for_update", "advisory_xact", "simultaneous",
                "short_timeout_flip", "timeout_50ms", "timeout_200ms", "timeout_1000ms"):
        summary = summarise_deadlock(runs)
        if "cycle_ms" in runs[0]:
            summary["cycle_ms"] = pgprobe.summarise([run["cycle_ms"] for run in runs])
        if name == "opposite_update":
            summary["after_error_sqlstates"] = sorted(
                {run["victim_after_error"]["sqlstate"] for run in runs
                 if run.get("victim_after_error")})
            summary["after_error_messages"] = sorted(
                {run["victim_after_error"]["message"] for run in runs
                 if run.get("victim_after_error")})
            summary["snapshot_blockers"] = sorted(
                {tuple(sorted(a["blockers"])) for run in runs for a in run["snapshot"]["activity"]
                 if a["blocker_count"]})
            summary["wait_events"] = sorted(
                {(a["wait_event_type"], a["wait_event"]) for run in runs
                 for a in run["snapshot"]["activity"] if a["blocker_count"]})
            summary["waiting_locktypes"] = sorted(
                {(w["locktype"], w["mode"]) for run in runs for w in run["snapshot"]["waiting_locks"]})
        return summary
    if name == "three_ring":
        victims = {"a": 0, "b": 0, "c": 0}
        for run in runs:
            victims[run["victim"]] = victims.get(run["victim"], 0) + 1
        errors = [run[run["victim"]] for run in runs]
        return {"victims": victims,
                "sqlstates": sorted({e["sqlstate"] for e in errors if e.get("sqlstate")}),
                "messages": sorted({e["message"] for e in errors}),
                "classes": sorted({e["class"] for e in errors}),
                "detail_lines": sorted({len((e.get("detail") or "").splitlines()) for e in errors}),
                "latency_ms": pgprobe.summarise([e["at_ms"] for e in errors]),
                "cycle_ms": pgprobe.summarise([run["cycle_ms"] for run in runs
                                               if run["cycle_ms"] is not None])}
    if name == "ordered_control":
        return {"waited_ms": pgprobe.summarise([run["b"]["at_ms"] for run in runs]),
                "all_ok": all(run["b"]["ok"] for run in runs),
                "balances": sorted({tuple(run["balances"]) for run in runs}),
                "commit_at_ms": sorted({run["commit_at_ms"] for run in runs})}
    if name == "no_cycle_control":
        return {"waited_ms": pgprobe.summarise([run["b"]["at_ms"] for run in runs]),
                "all_ok": all(run["b"]["ok"] for run in runs),
                "hold_ms": runs[0]["hold_ms"],
                "balances": sorted({tuple(run["balances"]) for run in runs})}
    if name == "lock_timeout":
        return {"sqlstates": sorted({run["b"]["sqlstate"] for run in runs}),
                "messages": sorted({run["b"]["message"] for run in runs}),
                "classes": sorted({run["b"]["class"] for run in runs}),
                "at_ms": pgprobe.summarise([run["b"]["at_ms"] for run in runs]),
                "unblocked_ms": pgprobe.summarise([run["a_unblocked_ms"] for run in runs]),
                "after_error_sqlstates": sorted({run["b_after_error"]["sqlstate"] for run in runs
                                                 if run.get("b_after_error")}),
                "after_error_messages": sorted({run["b_after_error"]["message"] for run in runs
                                                if run.get("b_after_error")}),
                "a_all_ok": all(run["a"]["ok"] for run in runs),
                "balances": sorted({tuple(run["balances_after_rollback"]) for run in runs})}
    if name == "nowait":
        return {"sqlstates": sorted({run["b"]["sqlstate"] for run in runs}),
                "messages": sorted({run["b"]["message"] for run in runs}),
                "classes": sorted({run["b"]["class"] for run in runs}),
                "at_ms": pgprobe.summarise([run["b"]["at_ms"] for run in runs]),
                "after_error_sqlstates": sorted({run["b_after_error"]["sqlstate"] for run in runs
                                                 if run.get("b_after_error")}),
                "after_error_messages": sorted({run["b_after_error"]["message"] for run in runs
                                                if run.get("b_after_error")})}
    if name == "skip_locked":
        return {"ids": sorted({tuple(run["b"]["ids"]) for run in runs}),
                "at_ms": pgprobe.summarise([run["b"]["at_ms"] for run in runs])}
    if name == "statement_timeout":
        return {"sqlstates": sorted({run["b"]["sqlstate"] for run in runs}),
                "messages": sorted({run["b"]["message"] for run in runs}),
                "classes": sorted({run["b"]["class"] for run in runs}),
                "at_ms": pgprobe.summarise([run["b"]["at_ms"] for run in runs]),
                "after_error_sqlstates": sorted({run["b_after_error"]["sqlstate"] for run in runs
                                                 if run.get("b_after_error")}),
                "after_error_messages": sorted({run["b_after_error"]["message"] for run in runs
                                                if run.get("b_after_error")})}
    if name in ("serialization_rr", "read_committed_control"):
        return {"ok_runs": sum(1 for run in runs if run["r2"]["ok"]),
                "sqlstates": sorted({run["r2"].get("sqlstate") for run in runs
                                     if not run["r2"]["ok"]}),
                "messages": sorted({run["r2"].get("message") for run in runs
                                    if not run["r2"]["ok"]}),
                "classes": sorted({run["r2"].get("class") for run in runs if not run["r2"]["ok"]}),
                "at_ms": pgprobe.summarise([run["r2"]["at_ms"] for run in runs]),
                "snapshot_balance": sorted({run.get("r2_snapshot_balance") for run in runs
                                            if run.get("r2_snapshot_balance") is not None}),
                "balances": sorted({tuple(run["balances"]) for run in runs
                                    if run.get("balances")})}
    if name == "savepoint_recovery":
        return {"victims": sorted({run["victim"] for run in runs}),
                "sqlstates": sorted({run["a"].get("sqlstate") for run in runs if not run["a"]["ok"]}),
                "messages": sorted({run["a"].get("message") for run in runs if not run["a"]["ok"]}),
                "select_after_error_ok": [run["select_after_error"]["ok"] for run in runs],
                "b_still_blocked": [run["b_still_blocked_after_savepoint_rollback"] for run in runs],
                "b_unblocked_ms": pgprobe.summarise([run["b_unblocked_ms"] for run in runs]),
                "b_after": [run["b"]["ok"] for run in runs],
                "balances": sorted({tuple(run["balances"]) for run in runs}),
                "latency_ms": pgprobe.summarise([run["a"]["at_ms"] for run in runs])}
    if name == "retry_pair":
        return {"a_attempts": [run["a"]["attempts"] for run in runs],
                "b_attempts": [run["b"]["attempts"] for run in runs],
                "seen_sqlstates": sorted({s for run in runs for s in
                                          run["a"]["sqlstates"] + run["b"]["sqlstates"]}),
                "delays": sorted({tuple(run["a"]["delays"] + run["b"]["delays"]) for run in runs}),
                "results": sorted({(run["a"]["result"], run["b"]["result"]) for run in runs}),
                "balances": sorted({tuple(run["balances"]) for run in runs}),
                "wall_ms": pgprobe.summarise([run["wall_ms"] for run in runs])}
    raise KeyError(name)


async def main_async() -> dict:
    report = {"runs_each": RUNS, "gap_ms": round(GAP_S * 1000), "balance": BALANCE, "cells": {}}
    with pgprobe.Cluster("deadlock") as cluster:
        admin = await asyncpg.connect(cluster.uri())
        try:
            await admin.execute("CREATE TABLE accounts (id int PRIMARY KEY, "
                                "balance int NOT NULL)")
            report["server_version"] = await admin.fetchval("SHOW server_version")
            report["deadlock_timeout_default"] = await admin.fetchval("SHOW deadlock_timeout")
            for name, cell in CELLS:
                runs = []
                for index in range(1, RUNS + 1):
                    record = await cell(cluster, admin)
                    record["run"] = index
                    runs.append(record)
                report["cells"][name] = {"runs": runs, "summary": summarise(name, runs)}
                summary = report["cells"][name]["summary"]
                print(f"{name:<24} {json.dumps(summary)[:150]}")
            await admin.close()
        finally:
            pass
    return report


def main() -> None:
    started = time.perf_counter()
    report = asyncio.run(main_async())
    report["elapsed_s"] = round(time.perf_counter() - started, 1)
    pgprobe.write_result("02_deadlock.json", report)
    print(f"wrote {OUT.name}: {len(report['cells'])} cells x {RUNS} runs, "
          f"{report['elapsed_s']} s")


if __name__ == "__main__":
    main()
