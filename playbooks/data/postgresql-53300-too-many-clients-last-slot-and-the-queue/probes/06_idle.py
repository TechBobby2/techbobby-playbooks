"""Idle slots: the two timeouts that hand a slot back, and what a pool does with a reaped one.

Cluster: max_connections=8, superuser_reserved_connections=1, so seven slots are available to
an application role. Case A fills those seven slots with a role whose idle_session_timeout is
1 s, then opens one admin connection and polls until the first and the last backend disappear.
Case B leaves one connection idle inside a transaction with a 500 ms
idle_in_transaction_session_timeout and times the termination. Case C leaves an idle pooled
connection to be reaped and asks the pool for a query afterwards.
"""
from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "06_idle.json"
RUNS = 5
MAX_CONNECTIONS = 8
SUPERUSER_RESERVED = 1
IDLE_SESSION_TIMEOUT_S = 1.0
IDLE_TXN_TIMEOUT_S = 0.5


def describe(exc: BaseException) -> dict:
    return {"class": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None),
            "message": str(exc).strip().splitlines()[0] if str(exc).strip() else ""}


async def poll_until_zero(admin: asyncpg.Connection, user: str, initial: int,
                          timeout: float = 6.0) -> dict:
    started = time.perf_counter()
    samples = [[0.0, initial]]
    deadline = started + timeout
    first_below = None
    while time.perf_counter() < deadline:
        count = await admin.fetchval(
            "SELECT count(*) FROM pg_stat_activity WHERE usename = $1", user)
        elapsed = (time.perf_counter() - started) * 1000.0
        if count != samples[-1][1]:
            samples.append([round(elapsed, 1), int(count)])
        if first_below is None and count < initial:
            first_below = elapsed
        if count == 0:
            return {"initial": initial, "first_freed_ms": round(first_below or elapsed, 1),
                    "all_freed_ms": round(elapsed, 1), "samples": samples}
        await asyncio.sleep(0.02)
    return {"initial": initial, "first_freed_ms": None, "all_freed_ms": None, "samples": samples}


async def case_idle_session(cluster: pgprobe.Cluster, dsn_app: str) -> dict:
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0, 10.0, "app")
    held = []
    refusal = None
    for _ in range(MAX_CONNECTIONS + 4):
        try:
            held.append(await asyncpg.connect(dsn_app))
        except Exception as exc:  # noqa: BLE001
            refusal = describe(exc)
            break
    accepted = len(held)
    # The admin connection is opened only after the wall is reached, so it takes no slot while
    # the application connections are being counted.
    admin = await asyncpg.connect(cluster.uri())
    started = time.perf_counter()
    reaped = await poll_until_zero(admin, "app", accepted)
    freed_after = (time.perf_counter() - started) * 1000.0
    victim_error = None
    if held:
        try:
            await held[0].fetchval("SELECT 1")
        except Exception as exc:  # noqa: BLE001
            victim_error = describe(exc)
    for conn in held:
        try:
            await conn.close()
        except Exception:  # noqa: BLE001
            pass
    await admin.close()
    reconnect_started = time.perf_counter()
    new_conn = await asyncpg.connect(dsn_app)
    reconnect_ms = (time.perf_counter() - reconnect_started) * 1000.0
    await new_conn.close()
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0, 10.0, "app")
    return {"accepted": accepted, "refusal": refusal, "reaped": reaped,
            "freed_after_ms": round(freed_after, 1),
            "victim_error": victim_error, "reconnect_ok": True,
            "reconnect_ms": round(reconnect_ms, 2)}


async def case_idle_txn(cluster: pgprobe.Cluster, dsn_txn: str) -> dict:
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0, 10.0, "txn")
    conn = await asyncpg.connect(dsn_txn)
    pid = await conn.fetchval("SELECT pg_backend_pid()")
    await conn.execute("BEGIN")
    await conn.fetchval("SELECT 1")
    admin = await asyncpg.connect(cluster.uri())
    started = time.perf_counter()
    gone_ms = None
    while time.perf_counter() - started < 5.0:
        count = await admin.fetchval("SELECT count(*) FROM pg_stat_activity WHERE pid = $1", pid)
        if count == 0:
            gone_ms = (time.perf_counter() - started) * 1000.0
            break
        await asyncio.sleep(0.01)
    await admin.close()
    error = None
    try:
        await conn.fetchval("SELECT 1")
    except Exception as exc:  # noqa: BLE001
        error = describe(exc)
    try:
        await conn.close()
    except Exception:  # noqa: BLE001
        pass
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0, 10.0, "txn")
    return {"gone_ms": round(gone_ms, 1) if gone_ms is not None else None, "error": error}


async def case_pool_idle(cluster: pgprobe.Cluster, dsn_app: str) -> dict:
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0, 10.0, "app")
    pool = await asyncpg.create_pool(dsn_app, min_size=1, max_size=1, timeout=10)
    first_pid = await pool.fetchval("SELECT pg_backend_pid()")
    await asyncio.sleep(IDLE_SESSION_TIMEOUT_S + 0.5)
    started = time.perf_counter()
    outcome: dict
    try:
        value = await pool.fetchval("SELECT 1")
        new_pid = await pool.fetchval("SELECT pg_backend_pid()")
        outcome = {"ok": value == 1, "replaced": new_pid != first_pid, "first_pid": first_pid}
    except Exception as exc:  # noqa: BLE001
        outcome = {"ok": False, "first_pid": first_pid, **describe(exc)}
    outcome["ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    await pool.close()
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0, 10.0, "app")
    return outcome


async def main() -> None:
    settings = {"max_connections": MAX_CONNECTIONS,
                "superuser_reserved_connections": SUPERUSER_RESERVED,
                "reserved_connections": 0}
    with pgprobe.Cluster("idle", settings) as cluster:
        cluster.psql("CREATE ROLE app LOGIN")
        cluster.psql("CREATE ROLE txn LOGIN")
        cluster.psql("CREATE DATABASE appdb OWNER app")
        cluster.psql(f"ALTER ROLE app SET idle_session_timeout = '{int(IDLE_SESSION_TIMEOUT_S * 1000)}ms'",
                     database="appdb")
        cluster.psql(f"ALTER ROLE txn SET idle_in_transaction_session_timeout = "
                     f"'{int(IDLE_TXN_TIMEOUT_S * 1000)}ms'", database="appdb")
        cluster.psql("GRANT ALL ON DATABASE appdb TO txn")
        dsn_app = cluster.uri(user="app", database="appdb")
        dsn_txn = cluster.uri(user="txn", database="appdb")

        idle_runs = []
        for _ in range(RUNS):
            idle_runs.append(await case_idle_session(cluster, dsn_app))
            print("idle", {k: idle_runs[-1][k] for k in
                           ("accepted", "freed_after_ms", "reconnect_ok")},
                  idle_runs[-1]["reaped"]["all_freed_ms"])
        txn_runs = []
        for _ in range(RUNS):
            txn_runs.append(await case_idle_txn(cluster, dsn_txn))
            print("txn", txn_runs[-1])
        pool_runs = []
        for _ in range(RUNS):
            pool_runs.append(await case_pool_idle(cluster, dsn_app))
            print("pool", pool_runs[-1])

        log_text = cluster.log.read_text(errors="replace")
        payload = {
            "config": {"max_connections": MAX_CONNECTIONS,
                       "superuser_reserved_connections": SUPERUSER_RESERVED,
                       "idle_session_timeout_s": IDLE_SESSION_TIMEOUT_S,
                       "idle_in_transaction_session_timeout_s": IDLE_TXN_TIMEOUT_S,
                       "server_log_idle_session_lines": log_text.count(
                           "terminating connection due to idle-session timeout"),
                       "server_log_idle_txn_lines": log_text.count(
                           "terminating connection due to idle-in-transaction timeout")},
            "runs_each": RUNS,
            "idle_session": {
                "runs": idle_runs,
                "accepted": pgprobe.summarise([r["accepted"] for r in idle_runs]),
                "refusal_class": idle_runs[0]["refusal"]["class"] if idle_runs[0]["refusal"] else None,
                "refusal_sqlstate": idle_runs[0]["refusal"]["sqlstate"] if idle_runs[0]["refusal"] else None,
                "refusal_message": idle_runs[0]["refusal"]["message"] if idle_runs[0]["refusal"] else None,
                "first_freed_ms": pgprobe.summarise([r["reaped"]["first_freed_ms"] for r in idle_runs]),
                "all_freed_ms": pgprobe.summarise([r["reaped"]["all_freed_ms"] for r in idle_runs]),
                "victim_error_classes": sorted({(r["victim_error"] or {}).get("class", "none")
                                                for r in idle_runs}),
                "victim_error_messages": sorted({(r["victim_error"] or {}).get("message", "")
                                                 for r in idle_runs}),
                "reconnect_ok": all(r["reconnect_ok"] for r in idle_runs),
                "reconnect_ms": pgprobe.summarise([r["reconnect_ms"] for r in idle_runs]),
            },
            "idle_txn": {
                "runs": txn_runs,
                "gone_ms": pgprobe.summarise([r["gone_ms"] for r in txn_runs]),
                "error_classes": sorted({(r["error"] or {}).get("class", "none") for r in txn_runs}),
                "error_messages": sorted({(r["error"] or {}).get("message", "") for r in txn_runs}),
            },
            "pool_idle": {
                "runs": pool_runs,
                "ok": all(r["ok"] for r in pool_runs),
                "replaced": all(r.get("replaced") for r in pool_runs),
                "classes": sorted({r.get("class", "none") for r in pool_runs}),
                "ms": pgprobe.summarise([r["ms"] for r in pool_runs]),
            },
        }
        pgprobe.write_result("06_idle.json", payload)
        print("written")


if __name__ == "__main__":
    asyncio.run(main())
