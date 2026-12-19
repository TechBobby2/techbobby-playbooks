"""Follow-up cells on the same private PostgreSQL 16.2 cluster: the gaps the first probe left.

Part 1  ring_of_four        four sessions, a -> b -> c -> d -> a, 50 ms between the waits
Part 2  simultaneous_30     30 more runs of the both-at-once cell, to look at the victim split
Part 3  fk_key_share        a foreign-key check (FOR KEY SHARE) against an UPDATE of the key
Part 4  skip_locked_queue   4 workers claiming 24 jobs with SKIP LOCKED, and the FOR UPDATE control
Part 5  rr_after_error      what the next statement returns after REPEATABLE READ raises 40001

Every cell runs against a cluster created for this probe (pgdata/extra) and stopped on exit.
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
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "05_extra.json"
RUNS = 5
SIMULTANEOUS_RUNS = 30
GAP_S = 0.1                 # the second waiter starts this long after the first
RING_GAP_S = 0.05           # ring cells: 50 ms between each following waiter
BALANCE = 100
QUEUE_JOBS = 24
QUEUE_WORKERS = 4
QUEUE_WORK_S = 0.04         # simulated work while a claimed row is held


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


async def quiet_rollback(conn: asyncpg.Connection) -> None:
    try:
        await conn.execute("ROLLBACK")
    except Exception:  # noqa: BLE001 - already rolled back or closed
        pass


async def reset_accounts(admin: asyncpg.Connection, rows: int = 3) -> None:
    await admin.execute("TRUNCATE accounts")
    values = ",".join(f"({i},{BALANCE})" for i in range(1, rows + 1))
    await admin.execute(f"INSERT INTO accounts VALUES {values}")


async def balances(admin: asyncpg.Connection) -> list[int]:
    return [r["balance"] for r in await admin.fetch(
        "SELECT balance FROM accounts ORDER BY id")]


# --------------------------------------------------------------------------- ring of four

async def cell_ring_of_four(cluster, admin) -> dict:
    """a: 1 then 2, b: 2 then 3, c: 3 then 4, d: 4 then 1 -- a ring of four."""
    await reset_accounts(admin, 4)
    conns = {name: await asyncpg.connect(cluster.uri()) for name in ("a", "b", "c", "d")}
    box: dict = {}
    released: set = set()
    tasks: dict = {}
    try:
        for conn in conns.values():
            await conn.execute("BEGIN")
        for index, name in enumerate(("a", "b", "c", "d"), start=1):
            await conns[name].execute(
                f"UPDATE accounts SET balance = balance - 10 WHERE id = {index}")

        async def timed(name: str, coro, t0: float) -> None:
            try:
                await coro
                box[name] = {"ok": True, "at_ms": ms(t0)}
            except Exception as exc:  # noqa: BLE001
                box[name] = {"ok": False, **describe(exc), "at_ms": ms(t0)}

        t0 = time.perf_counter()
        tasks["a"] = asyncio.create_task(timed(
            "a", conns["a"].execute("UPDATE accounts SET balance = balance + 10 "
                                    "WHERE id = 2"), t0))
        await asyncio.sleep(RING_GAP_S)
        tasks["b"] = asyncio.create_task(timed(
            "b", conns["b"].execute("UPDATE accounts SET balance = balance + 10 "
                                    "WHERE id = 3"), t0))
        await asyncio.sleep(RING_GAP_S)
        tasks["c"] = asyncio.create_task(timed(
            "c", conns["c"].execute("UPDATE accounts SET balance = balance + 10 "
                                    "WHERE id = 4"), t0))
        await asyncio.sleep(RING_GAP_S)
        t_last = time.perf_counter()
        tasks["d"] = asyncio.create_task(timed(
            "d", conns["d"].execute("UPDATE accounts SET balance = balance + 10 "
                                    "WHERE id = 1"), t0))
        pending = set(tasks.values())
        deadline = time.monotonic() + 15
        while pending:
            done, pending = await asyncio.wait(pending, timeout=5,
                                               return_when=asyncio.FIRST_COMPLETED)
            if not done:
                raise TimeoutError("ring_of_four did not settle")
            for name in ("a", "b", "c", "d"):
                if name in box and name not in released and box[name]["ok"]:
                    await quiet_rollback(conns[name])       # release the lock the next waiter needs
                    released.add(name)
            if time.monotonic() > deadline:
                raise TimeoutError("ring_of_four deadline")
        result = {name: box[name] for name in ("a", "b", "c", "d")}
        victims = [name for name in ("a", "b", "c", "d") if not result[name]["ok"]]
        victim = victims[0] if victims else None
        await asyncio.gather(*(quiet_rollback(conn) for conn in conns.values()))
        error = result[victim] if victim else {}
        return {"a": result["a"], "b": result["b"], "c": result["c"], "d": result["d"],
                "victim": victim, "victims": victims,
                "detail_lines": len((error.get("detail") or "").splitlines()) if victim else None,
                "cycle_ms": round(error["at_ms"] - (t_last - t0) * 1000.0, 1)
                if victim else None}
    finally:
        for conn in conns.values():
            await conn.close()


# --------------------------------------------------------------------------- 30-run simultaneous

async def simultaneous_once(cluster, admin) -> dict:
    await reset_accounts(admin, 3)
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


async def cell_simultaneous_30(cluster, admin) -> list[dict]:
    runs = []
    for _ in range(SIMULTANEOUS_RUNS):
        runs.append(await simultaneous_once(cluster, admin))
    return runs


# --------------------------------------------------------------------------- foreign key cycle

async def cell_fk_key_share(cluster, admin) -> dict:
    """a inserts a child row for parent 2 (FOR KEY SHARE on parent 2), b updates parent 1's
    key (FOR UPDATE), then a inserts a child row for parent 1 (blocked) and b updates
    parent 2's key (blocked)."""
    await admin.execute("TRUNCATE child, parent")
    await admin.execute("INSERT INTO parent VALUES (1, 'p1'), (2, 'p2')")
    a = await asyncpg.connect(cluster.uri())
    b = await asyncpg.connect(cluster.uri())
    try:
        await a.execute("BEGIN")
        await b.execute("BEGIN")
        await a.execute("INSERT INTO child (id, parent_id) VALUES (3, 2)")
        await b.execute("UPDATE parent SET id = 10 WHERE id = 1")
        t0 = time.perf_counter()
        task_a = asyncio.create_task(
            a.execute("INSERT INTO child (id, parent_id) VALUES (4, 1)"))
        await asyncio.sleep(GAP_S)
        t1 = time.perf_counter()
        task_b = asyncio.create_task(
            b.execute("UPDATE parent SET id = 20 WHERE id = 2"))
        a_out, b_out = await asyncio.gather(settle(task_a, t0), settle(task_b, t0))
        victim = "a" if not a_out["ok"] else ("b" if not b_out["ok"] else None)
        victim_conn = a if victim == "a" else b
        after = None
        try:
            await victim_conn.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001 - 25P02 is the expected answer
            after = {"sqlstate": getattr(exc, "sqlstate", None), "message": str(exc).strip()}
        other = b if victim == "a" else a
        if victim == "a":
            await quiet_rollback(a)
            await b.execute("COMMIT")
        else:
            await quiet_rollback(b)
            await a.execute("COMMIT")
        parents = [r["id"] for r in await admin.fetch("SELECT id FROM parent ORDER BY id")]
        children = [r["id"] for r in await admin.fetch("SELECT id FROM child ORDER BY id")]
        error = a_out if victim == "a" else b_out
        return {"a": a_out, "b": b_out, "victim": victim,
                "victim_after_error": after,
                "cycle_ms": round(error["at_ms"] - (t1 - t0) * 1000.0, 1) if victim else None,
                "parents_after": parents, "children_after": children,
                "other_committed": other is not None}
    finally:
        await quiet_rollback(a)
        await quiet_rollback(b)
        await a.close()
        await b.close()


# --------------------------------------------------------------------------- SKIP LOCKED queue

async def queue_once(cluster, admin, *, skip: bool) -> dict:
    await admin.execute("TRUNCATE jobs")
    await admin.execute(
        "INSERT INTO jobs (id, status, worker) "
        "SELECT g, 'pending', NULL FROM generate_series(1, $1) AS g", QUEUE_JOBS)
    clause = "FOR UPDATE SKIP LOCKED" if skip else "FOR UPDATE"
    claims: dict[int, list[int]] = {w: [] for w in range(1, QUEUE_WORKERS + 1)}
    errors: list[dict] = []
    state = {"in_flight": 0, "max_in_flight": 0, "empty_fetches": 0}

    async def worker(number: int) -> None:
        conn = await asyncpg.connect(cluster.uri())
        try:
            while True:
                try:
                    await conn.execute("BEGIN")
                    row = await conn.fetchrow(
                        "SELECT id FROM jobs WHERE status = 'pending' ORDER BY id "
                        f"LIMIT 1 {clause}")
                except Exception as exc:  # noqa: BLE001
                    errors.append(describe(exc))
                    await quiet_rollback(conn)
                    return
                if row is None:
                    await conn.execute("ROLLBACK")
                    state["empty_fetches"] += 1
                    return
                state["in_flight"] += 1
                state["max_in_flight"] = max(state["max_in_flight"], state["in_flight"])
                await asyncio.sleep(QUEUE_WORK_S)
                await conn.execute(
                    "UPDATE jobs SET status = 'done', worker = $1 WHERE id = $2",
                    number, row["id"])
                await conn.execute("COMMIT")
                state["in_flight"] -= 1
                claims[number].append(row["id"])
        finally:
            await conn.close()

    t0 = time.perf_counter()
    await asyncio.gather(*(worker(w) for w in range(1, QUEUE_WORKERS + 1)))
    wall_ms = ms(t0)
    done = await admin.fetchval("SELECT count(*) FROM jobs WHERE status = 'done'")
    pending = await admin.fetchval("SELECT count(*) FROM jobs WHERE status = 'pending'")
    claimed = [job for jobs in claims.values() for job in jobs]
    by_worker = [{"worker": w, "jobs": len(jobs)} for w, jobs in claims.items()]
    return {"wall_ms": wall_ms, "done": done, "pending": pending,
            "claimed": len(claimed), "unique_claimed": len(set(claimed)),
            "duplicates": len(claimed) - len(set(claimed)),
            "max_in_flight": state["max_in_flight"],
            "empty_fetches": state["empty_fetches"],
            "by_worker": by_worker, "errors": errors}


async def cell_skip_locked_queue(cluster, admin) -> list[dict]:
    return [await queue_once(cluster, admin, skip=True) for _ in range(RUNS)]


async def cell_for_update_queue(cluster, admin) -> list[dict]:
    return [await queue_once(cluster, admin, skip=False) for _ in range(RUNS)]


# --------------------------------------------------------------------------- 40001 then 25P02

async def cell_rr_after_error(cluster, admin) -> dict:
    await reset_accounts(admin, 3)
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
        after = None
        try:
            await r2.execute("SELECT 1")
        except Exception as exc:  # noqa: BLE001 - 25P02 is the expected answer
            after = {"sqlstate": getattr(exc, "sqlstate", None), "message": str(exc).strip()}
        await quiet_rollback(r2)
        return {"r2": out, "r2_after_error": after, "r2_snapshot_balance": seen,
                "commit_at_ms": 300}
    finally:
        await r1.close()
        await r2.close()


# --------------------------------------------------------------------------- summaries

def summarise_ring(runs: list[dict]) -> dict:
    victims = {name: 0 for name in ("a", "b", "c", "d")}
    for run in runs:
        victims[run["victim"]] = victims.get(run["victim"], 0) + 1
    errors = [run[run["victim"]] for run in runs if run["victim"]]
    return {"victims": victims,
            "sqlstates": sorted({e.get("sqlstate") for e in errors if e.get("sqlstate")}),
            "messages": sorted({e["message"] for e in errors}),
            "classes": sorted({e["class"] for e in errors}),
            "detail_lines": sorted({len((e.get("detail") or "").splitlines()) for e in errors}),
            "latency_ms": pgprobe.summarise([e["at_ms"] for e in errors]),
            "cycle_ms": pgprobe.summarise([run["cycle_ms"] for run in runs
                                           if run["cycle_ms"] is not None])}


def summarise_simultaneous(runs: list[dict]) -> dict:
    victims = {"a": 0, "b": 0}
    for run in runs:
        victims[run["victim"]] = victims.get(run["victim"], 0) + 1
    errors = [(run["a"] if not run["a"]["ok"] else run["b"]) for run in runs]
    return {"runs": len(runs), "victims": victims,
            "sqlstates": sorted({e.get("sqlstate") for e in errors if e.get("sqlstate")}),
            "messages": sorted({e["message"] for e in errors}),
            "classes": sorted({e["class"] for e in errors}),
            "detail_lines": sorted({len((e.get("detail") or "").splitlines()) for e in errors}),
            "latency_ms": pgprobe.summarise([e["at_ms"] for e in errors])}


def summarise_fk(runs: list[dict]) -> dict:
    victims = {"a": 0, "b": 0}
    for run in runs:
        victims[run["victim"]] = victims.get(run["victim"], 0) + 1
    errors = [run[run["victim"]] for run in runs if run["victim"]]
    contexts = sorted({e.get("context") for e in errors if e.get("context")})
    after = sorted({run["victim_after_error"]["sqlstate"] for run in runs
                    if run.get("victim_after_error")})
    return {"victims": victims,
            "sqlstates": sorted({e.get("sqlstate") for e in errors if e.get("sqlstate")}),
            "messages": sorted({e["message"] for e in errors}),
            "classes": sorted({e["class"] for e in errors}),
            "hints": sorted({e.get("hint") for e in errors if e.get("hint")}),
            "contexts": contexts,
            "detail_lines": sorted({len((e.get("detail") or "").splitlines()) for e in errors}),
            "after_error_sqlstates": after,
            "latency_ms": pgprobe.summarise([e["at_ms"] for e in errors]),
            "cycle_ms": pgprobe.summarise([run["cycle_ms"] for run in runs
                                           if run["cycle_ms"] is not None]),
            "parents_after": sorted({tuple(run["parents_after"]) for run in runs}),
            "children_after": sorted({tuple(run["children_after"]) for run in runs})}


def summarise_queue(runs: list[dict]) -> dict:
    return {
        "wall_ms": pgprobe.summarise([run["wall_ms"] for run in runs]),
        "max_in_flight": sorted({run["max_in_flight"] for run in runs}),
        "done": sorted({run["done"] for run in runs}),
        "pending": sorted({run["pending"] for run in runs}),
        "claimed": sorted({run["claimed"] for run in runs}),
        "unique_claimed": sorted({run["unique_claimed"] for run in runs}),
        "duplicates": sorted({run["duplicates"] for run in runs}),
        "error_runs": sum(1 for run in runs if run["errors"]),
        "by_worker": runs[0]["by_worker"],
    }


def summarise_rr_after(runs: list[dict]) -> dict:
    return {"sqlstates": sorted({run["r2"].get("sqlstate") for run in runs
                                 if not run["r2"]["ok"]}),
            "messages": sorted({run["r2"].get("message") for run in runs
                                if not run["r2"]["ok"]}),
            "classes": sorted({run["r2"].get("class") for run in runs
                               if not run["r2"]["ok"]}),
            "after_error_sqlstates": sorted({run["r2_after_error"]["sqlstate"] for run in runs
                                             if run.get("r2_after_error")}),
            "after_error_messages": sorted({run["r2_after_error"]["message"] for run in runs
                                            if run.get("r2_after_error")}),
            "snapshot_balance": sorted({run["r2_snapshot_balance"] for run in runs}),
            "at_ms": pgprobe.summarise([run["r2"]["at_ms"] for run in runs])}


async def main_async() -> dict:
    report: dict = {"runs_each": RUNS, "simultaneous_runs": SIMULTANEOUS_RUNS,
                    "gap_ms": round(GAP_S * 1000), "ring_gap_ms": round(RING_GAP_S * 1000),
                    "queue": {"jobs": QUEUE_JOBS, "workers": QUEUE_WORKERS,
                              "work_ms": round(QUEUE_WORK_S * 1000)},
                    "cells": {}}
    with pgprobe.Cluster("extra") as cluster:
        admin = await asyncpg.connect(cluster.uri())
        try:
            await admin.execute("CREATE TABLE accounts (id int PRIMARY KEY, "
                                "balance int NOT NULL)")
            await admin.execute("CREATE TABLE parent (id int PRIMARY KEY, note text)")
            await admin.execute("CREATE TABLE child (id int PRIMARY KEY, "
                                "parent_id int REFERENCES parent(id))")
            await admin.execute("CREATE TABLE jobs (id int PRIMARY KEY, "
                                "status text NOT NULL, worker int)")
            report["server_version"] = await admin.fetchval("SHOW server_version")
            async def repeat(fn, count: int = RUNS) -> list[dict]:
                return [await fn(cluster, admin) for _ in range(count)]

            cells = [
                ("ring_of_four", lambda: repeat(cell_ring_of_four), summarise_ring),
                ("simultaneous_30", lambda: repeat(simultaneous_once, SIMULTANEOUS_RUNS),
                 summarise_simultaneous),
                ("fk_key_share", lambda: repeat(cell_fk_key_share), summarise_fk),
                ("skip_locked_queue", lambda: cell_skip_locked_queue(cluster, admin),
                 summarise_queue),
                ("for_update_queue", lambda: cell_for_update_queue(cluster, admin),
                 summarise_queue),
                ("rr_after_error", lambda: repeat(cell_rr_after_error), summarise_rr_after),
            ]
            for name, cell, summary in cells:
                runs = await cell()
                for index, run in enumerate(runs, start=1):
                    run["run"] = index
                report["cells"][name] = {"runs": runs, "summary": summary(runs)}
                print(name, json.dumps(report["cells"][name]["summary"])[:220])
            await admin.close()
        finally:
            pass
    return report


def main() -> None:
    started = time.perf_counter()
    report = asyncio.run(main_async())
    report["elapsed_s"] = round(time.perf_counter() - started, 1)
    pgprobe.write_result("05_extra.json", report)
    print(f"wrote {OUT.name}: {len(report['cells'])} cells, {report['elapsed_s']} s")


if __name__ == "__main__":
    main()
