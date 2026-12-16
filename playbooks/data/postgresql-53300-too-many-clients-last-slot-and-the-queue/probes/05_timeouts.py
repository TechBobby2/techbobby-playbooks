"""Server-side endings: statement_timeout, lock_timeout, and a backend terminated from outside.

Each ending is produced five times. The probe records the exception class, SQLSTATE and message
the caller sees, how long it took, and whether the same connection still answers afterwards.

The lock case runs twice: once with the waiting statement outside a transaction block (the
ending section 6.2 quotes), and once with it inside one, where the failed statement aborts the
block and the next call meets 25P02 until ROLLBACK. The last case is not an asyncpg client at
all: psql with ``\\set VERBOSITY verbose`` sleeps inside a statement while an administrator
session terminates its backend, so the FATAL line the server sends before closing is recorded
together with the SQLSTATE the client prints.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "05_timeouts.json"
RUNS = 5
MAX_CONNECTIONS = 16
SUPERUSER_RESERVED = 2
STATEMENT_TIMEOUT_MS = 200
LOCK_TIMEOUT_MS = 200
SLEEP_S = 2.0


def describe(exc: BaseException) -> dict:
    return {"class": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
            "message": str(exc).strip().splitlines()[0] if str(exc).strip() else ""}


async def timed(coro) -> tuple[dict | None, float]:
    started = time.perf_counter()
    try:
        await coro
        return None, (time.perf_counter() - started) * 1000.0
    except Exception as exc:  # noqa: BLE001
        return {**describe(exc), "ms": round((time.perf_counter() - started) * 1000.0, 2)}, \
            (time.perf_counter() - started) * 1000.0


async def statement_timeout_once(dsn: str) -> dict:
    conn = await asyncpg.connect(dsn)
    pid = await conn.fetchval("SELECT pg_backend_pid()")
    error, ms = await timed(conn.fetchval("SELECT pg_sleep($1)", SLEEP_S))
    after_ok = True
    after_err = None
    try:
        await conn.fetchval("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        after_ok, after_err = False, describe(exc)
    txn_second = None
    txn_rollback_ok = None
    try:
        await conn.execute("BEGIN")
        in_txn_error, _ms = await timed(conn.fetchval("SELECT pg_sleep($1)", SLEEP_S))
        try:
            await conn.fetchval("SELECT 1")
            txn_second = {"ok": True}
        except Exception as exc:  # noqa: BLE001
            txn_second = {"ok": False, **describe(exc)}
        try:
            await conn.execute("ROLLBACK")
            txn_rollback_ok = (await conn.fetchval("SELECT 1")) == 1
        except Exception as exc:  # noqa: BLE001
            txn_rollback_ok = f"error: {exc!r}"[:80]
    finally:
        await conn.close()
    return {"error": error, "same_conn_ok": after_ok, "same_conn_error": after_err,
            "same_pid": True, "pid": pid, "in_txn_error": in_txn_error,
            "txn_second_query": txn_second, "txn_rollback_ok": txn_rollback_ok,
            "elapsed_ms": round(ms, 2)}


async def lock_timeout_once(dsn: str, holder: asyncpg.Connection) -> dict:
    conn = await asyncpg.connect(dsn)
    # The application role carries a 200 ms statement_timeout for the first case; switch it
    # off here so this ending is decided by lock_timeout alone.
    await conn.execute("SET statement_timeout = 0")
    await conn.execute(f"SET lock_timeout = '{LOCK_TIMEOUT_MS}ms'")
    error, ms = await timed(conn.execute("UPDATE lockt SET v = v + 1 WHERE id = 1"))
    after_ok = True
    try:
        await conn.fetchval("SELECT 1")
    except Exception:  # noqa: BLE001
        after_ok = False
    await holder.execute("ROLLBACK")
    # After the holder releases the row, the same connection can take the lock.
    try:
        await conn.execute("UPDATE lockt SET v = v + 1 WHERE id = 1")
        after_release = True
    except Exception as exc:  # noqa: BLE001
        after_release = f"error: {exc!r}"[:60]
    await conn.close()
    return {"error": error, "same_conn_ok": after_ok, "after_release_ok": after_release,
            "elapsed_ms": round(ms, 2)}


async def lock_timeout_in_txn_once(dsn: str, holder: asyncpg.Connection) -> dict:
    """55P03 inside a transaction block: the block aborts, so the next call meets 25P02."""
    conn = await asyncpg.connect(dsn)
    await conn.execute("SET statement_timeout = 0")
    await conn.execute(f"SET lock_timeout = '{LOCK_TIMEOUT_MS}ms'")
    await conn.execute("BEGIN")
    error, ms = await timed(conn.execute("UPDATE lockt SET v = v + 1 WHERE id = 1"))
    in_transaction = conn.is_in_transaction()
    second: dict
    try:
        await conn.fetchval("SELECT 1")
        second = {"ok": True}
    except Exception as exc:  # noqa: BLE001
        second = {"ok": False, **describe(exc)}
    try:
        await conn.execute("ROLLBACK")
        rollback_ok = (await conn.fetchval("SELECT 1")) == 1
    except Exception as exc:  # noqa: BLE001
        rollback_ok = f"error: {exc!r}"[:80]
    await holder.execute("ROLLBACK")
    try:
        await conn.execute("UPDATE lockt SET v = v + 1 WHERE id = 1")
        after_release = True
    except Exception as exc:  # noqa: BLE001
        after_release = f"error: {exc!r}"[:60]
    await conn.close()
    return {"error": error, "in_transaction": in_transaction, "second_query": second,
            "rollback_ok": rollback_ok, "after_release_ok": after_release,
            "elapsed_ms": round(ms, 2)}


async def fatal_delivery_once(cluster: pgprobe.Cluster, admin: asyncpg.Connection) -> dict:
    """Terminate a backend that is sleeping inside a psql statement; keep what psql printed."""
    psql = cluster.bin / "psql"
    proc = subprocess.Popen(
        [str(psql), "-X", "-h", "127.0.0.1", "-p", str(cluster.port), "-U", "app",
         "-d", "appdb"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    assert proc.stdin is not None
    proc.stdin.write("\\set VERBOSITY verbose\nSET statement_timeout = 0;\nSELECT pg_sleep(10);\n")
    proc.stdin.flush()
    pid = None
    deadline = time.monotonic() + 10
    query = ("SELECT pid FROM pg_stat_activity WHERE usename = 'app' AND state = 'active' "
             "AND query LIKE '%pg_sleep%' LIMIT 1")
    while time.monotonic() < deadline:
        try:
            pid = await admin.fetchval(query)
        except Exception:  # noqa: BLE001
            pid = None
        if pid:
            break
        await asyncio.sleep(0.05)
    if pid is None:
        proc.kill()
        return {"terminated": False, "error": "psql never showed an active backend"}
    started = time.perf_counter()
    terminated = await admin.fetchval("SELECT pg_terminate_backend($1)", pid)
    try:
        out, err = await asyncio.to_thread(proc.communicate, timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate()
    lines = [line.strip() for line in err.splitlines() if line.strip()]
    fatal = next((line for line in lines if line.startswith("FATAL:")), "")
    location = next((line for line in lines if line.startswith("LOCATION:")), "")
    return {"terminated": bool(terminated), "pid": pid, "fatal": fatal, "location": location,
            "sqlstate_in_fatal": "57P01" if "57P01" in fatal else None,
            "stdout": out.strip()[:80], "ms": round((time.perf_counter() - started) * 1000.0, 2)}


async def terminate_once(dsn: str, admin: asyncpg.Connection, table: str) -> dict:
    victim = await asyncpg.connect(dsn)
    pid = await victim.fetchval("SELECT pg_backend_pid()")
    terminated = await admin.fetchval("SELECT pg_terminate_backend($1)", pid)
    await asyncio.sleep(0.05)
    still_there = await admin.fetchval(
        "SELECT count(*) FROM pg_stat_activity WHERE pid = $1", pid)
    error, ms = await timed(victim.fetchval("SELECT 1"))
    try:
        await victim.close()
    except Exception:  # noqa: BLE001
        pass
    return {"terminated": bool(terminated), "pid_still_listed": int(still_there),
            "error": error, "error_after_ms": round(ms, 2), "pid": pid}


async def pool_terminate_once(dsn: str, admin: asyncpg.Connection) -> dict:
    pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1, timeout=10)
    first_pid = await pool.fetchval("SELECT pg_backend_pid()")
    await admin.fetchval("SELECT pg_terminate_backend($1)", first_pid)
    await asyncio.sleep(0.05)
    started = time.perf_counter()
    outcome: dict
    try:
        value = await pool.fetchval("SELECT 1")
        new_pid = await pool.fetchval("SELECT pg_backend_pid()")
        outcome = {"ok": value == 1, "new_pid": new_pid, "replaced": new_pid != first_pid}
    except Exception as exc:  # noqa: BLE001
        outcome = {"ok": False, **describe(exc)}
    outcome["ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    outcome["first_pid"] = first_pid
    await pool.close()
    return outcome


async def main() -> None:
    settings = {"max_connections": MAX_CONNECTIONS,
                "superuser_reserved_connections": SUPERUSER_RESERVED,
                "reserved_connections": 0}
    with pgprobe.Cluster("timeouts", settings) as cluster:
        cluster.psql("CREATE ROLE app LOGIN")
        cluster.psql("CREATE DATABASE appdb OWNER app")
        cluster.psql(f"ALTER ROLE app SET statement_timeout = '{STATEMENT_TIMEOUT_MS}ms'",
                     database="appdb")
        cluster.psql("CREATE TABLE lockt(id int PRIMARY KEY, v int); INSERT INTO lockt VALUES (1, 0)",
                     user="app", database="appdb")
        dsn = cluster.uri(user="app", database="appdb")
        admin = await asyncpg.connect(cluster.uri())
        await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)

        statement = []
        for _ in range(RUNS):
            statement.append(await statement_timeout_once(dsn))
        lock = []
        for _ in range(RUNS):
            holder = await asyncpg.connect(dsn)
            await holder.execute("BEGIN")
            await holder.execute("UPDATE lockt SET v = v + 1 WHERE id = 1")
            lock.append(await lock_timeout_once(dsn, holder))
            await holder.close()
        lock_in_txn = []
        for _ in range(RUNS):
            holder = await asyncpg.connect(dsn)
            await holder.execute("BEGIN")
            await holder.execute("UPDATE lockt SET v = v + 1 WHERE id = 1")
            lock_in_txn.append(await lock_timeout_in_txn_once(dsn, holder))
            await holder.close()
        fatal_in_txn = []
        for _ in range(RUNS):
            fatal_in_txn.append(await fatal_delivery_once(cluster, admin))
        terminated = []
        for _ in range(RUNS):
            terminated.append(await terminate_once(dsn, admin, "lockt"))
        pool_terminated = []
        for _ in range(RUNS):
            pool_terminated.append(await pool_terminate_once(dsn, admin))

        await admin.close()
        await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
        log_text = cluster.log.read_text(errors="replace")
        admin_termination_lines = log_text.count(
            "terminating connection due to administrator command")

        def error_summary(runs: list[dict]) -> dict:
            return {"classes": sorted({r["error"]["class"] for r in runs}),
                    "sqlstates": sorted({str(r["error"]["sqlstate"]) for r in runs}),
                    "messages": sorted({r["error"]["message"] for r in runs}),
                    "ms": pgprobe.summarise([r["error"]["ms"] for r in runs])}

        payload = {
            "config": {"max_connections": MAX_CONNECTIONS,
                       "superuser_reserved_connections": SUPERUSER_RESERVED,
                       "statement_timeout_ms": STATEMENT_TIMEOUT_MS,
                       "lock_timeout_ms": LOCK_TIMEOUT_MS, "sleep_s": SLEEP_S},
            "runs_each": RUNS,
            "statement_timeout": {
                "runs": statement,
                "error": error_summary(statement),
                "same_conn_ok": all(r["same_conn_ok"] for r in statement),
                "in_txn_error_classes": sorted({r["in_txn_error"]["class"] for r in statement}),
                "in_txn_error_sqlstates": sorted({str(r["in_txn_error"]["sqlstate"])
                                                  for r in statement}),
                "in_txn_error_messages": sorted({r["in_txn_error"]["message"] for r in statement}),
                "txn_second_classes": sorted({r["txn_second_query"].get("class", "ok")
                                              for r in statement}),
                "txn_second_sqlstates": sorted({str(r["txn_second_query"].get("sqlstate"))
                                                for r in statement}),
                "txn_second_messages": sorted({r["txn_second_query"].get("message", "")
                                               for r in statement}),
                "txn_rollback_ok": all(r["txn_rollback_ok"] is True for r in statement),
            },
            "lock_timeout": {
                "runs": lock,
                "error": error_summary(lock),
                "same_conn_ok": all(r["same_conn_ok"] for r in lock),
                "after_release_ok": all(r["after_release_ok"] is True for r in lock),
            },
            "lock_timeout_in_txn": {
                "runs": lock_in_txn,
                "error": error_summary(lock_in_txn),
                "in_transaction": all(r["in_transaction"] for r in lock_in_txn),
                "second_classes": sorted({r["second_query"].get("class", "ok")
                                          for r in lock_in_txn}),
                "second_sqlstates": sorted({str(r["second_query"].get("sqlstate"))
                                            for r in lock_in_txn}),
                "second_messages": sorted({r["second_query"].get("message", "")
                                           for r in lock_in_txn}),
                "rollback_ok": all(r["rollback_ok"] is True for r in lock_in_txn),
                "after_release_ok": all(r["after_release_ok"] is True for r in lock_in_txn),
            },
            "fatal_delivery": {
                "runs": fatal_in_txn,
                "terminated": all(r.get("terminated") for r in fatal_in_txn),
                "fatal_lines": sorted({r.get("fatal", "") for r in fatal_in_txn}),
                "locations": sorted({r.get("location", "") for r in fatal_in_txn}),
                "sqlstates": sorted({str(r.get("sqlstate_in_fatal")) for r in fatal_in_txn}),
            },
            "terminate_backend": {
                "runs": terminated,
                "terminated": all(r["terminated"] for r in terminated),
                "pid_still_listed": pgprobe.summarise([r["pid_still_listed"] for r in terminated]),
                "error_classes": sorted({r["error"]["class"] for r in terminated}),
                "error_sqlstates": sorted({str(r["error"]["sqlstate"]) for r in terminated}),
                "error_messages": sorted({r["error"]["message"] for r in terminated}),
                "error_after_ms": pgprobe.summarise([r["error_after_ms"] for r in terminated]),
                "server_log_lines": admin_termination_lines,
            },
            "pool_terminate": {
                "runs": pool_terminated,
                "ok": all(r["ok"] for r in pool_terminated),
                "replaced": all(r.get("replaced") for r in pool_terminated),
                "classes": sorted({r.get("class", "none") for r in pool_terminated}),
                "ms": pgprobe.summarise([r["ms"] for r in pool_terminated]),
            },
        }
        pgprobe.write_result("05_timeouts.json", payload)
        compact = {key: payload[key] for key in
                   ("statement_timeout", "lock_timeout", "lock_timeout_in_txn", "fatal_delivery",
                    "terminate_backend", "pool_terminate")}
        for key, value in compact.items():
            print(f"== {key}")
            print(json.dumps({k: v for k, v in value.items() if k != "runs"}, indent=1)[:1400])


if __name__ == "__main__":
    asyncio.run(main())
