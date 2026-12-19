"""Live tests against a private PostgreSQL cluster started for this test module only.

Every session lowers deadlock_timeout to 50 ms so a real 40P01 takes about 0.15 s. The cluster
is created under pgdata/pytest_lockguard and stopped when the module finishes.
"""
from __future__ import annotations

import asyncio

import asyncpg
import pytest

import lockguard
import pgprobe

DEADLOCK_TIMEOUT = "50ms"


@pytest.fixture(scope="module")
def cluster():
    instance = pgprobe.Cluster("pytest_lockguard", {})
    instance.start()
    try:
        async def setup():
            conn = await asyncpg.connect(instance.uri())
            try:
                await conn.execute("CREATE TABLE IF NOT EXISTS accounts (id int PRIMARY KEY, "
                                   "balance int NOT NULL)")
            finally:
                await conn.close()

        asyncio.run(setup())
        yield instance
    finally:
        instance.stop()


async def reset(cluster):
    conn = await asyncpg.connect(cluster.uri())
    try:
        await conn.execute("TRUNCATE accounts")
        await conn.execute("INSERT INTO accounts VALUES (1,100),(2,100),(3,100)")
    finally:
        await conn.close()


async def balances(cluster):
    conn = await asyncpg.connect(cluster.uri())
    try:
        rows = await conn.fetch("SELECT balance FROM accounts ORDER BY id")
        return [row["balance"] for row in rows]
    finally:
        await conn.close()


def test_live_opposite_updates_end_in_40p01_on_the_first_waiter(cluster):
    async def scenario():
        await reset(cluster)
        a = await asyncpg.connect(cluster.uri())
        b = await asyncpg.connect(cluster.uri())
        try:
            for conn in (a, b):
                await conn.execute(f"SET deadlock_timeout = '{DEADLOCK_TIMEOUT}'")
            await a.execute("BEGIN")
            await b.execute("BEGIN")
            await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
            task_a = asyncio.create_task(
                a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2"))
            await asyncio.sleep(0.02)
            task_b = asyncio.create_task(
                b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
            outcomes = {}
            for name, task in (("a", task_a), ("b", task_b)):
                try:
                    await task
                    outcomes[name] = None
                except Exception as exc:  # noqa: BLE001
                    outcomes[name] = exc
            await a.execute("ROLLBACK")
            await b.execute("ROLLBACK")
            return outcomes
        finally:
            await a.close()
            await b.close()

    outcomes = asyncio.run(scenario())
    error = outcomes["a"]
    assert isinstance(error, asyncpg.exceptions.DeadlockDetectedError)
    assert error.sqlstate == "40P01" and outcomes["b"] is None
    verdict = lockguard.classify(error)
    assert verdict.kind == "deadlock" and verdict.retry is True
    assert "waits for ShareLock on transaction" in (error.detail or "")


def test_live_ordered_updates_commit_without_an_error(cluster):
    async def scenario():
        await reset(cluster)
        a = await asyncpg.connect(cluster.uri())
        b = await asyncpg.connect(cluster.uri())
        try:
            await a.execute("BEGIN")
            await a.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            await b.execute("BEGIN")
            task_b = asyncio.create_task(
                b.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1"))
            await asyncio.sleep(0.05)
            await a.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
            await a.execute("COMMIT")
            await task_b
            await b.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
            await b.execute("COMMIT")
            return True
        finally:
            await a.close()
            await b.close()

    assert asyncio.run(scenario()) is True
    assert asyncio.run(balances(cluster)) == [80, 120, 100]


def test_live_retry_transaction_lets_both_units_commit(cluster):
    async def scenario():
        await reset(cluster)
        a = await asyncpg.connect(cluster.uri())
        b = await asyncpg.connect(cluster.uri())
        for conn in (a, b):
            await conn.execute(f"SET deadlock_timeout = '{DEADLOCK_TIMEOUT}'")

        async def body_a(conn):
            await conn.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            await asyncio.sleep(0.02)
            await conn.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
            return "a"

        async def body_b(conn):
            await conn.execute("UPDATE accounts SET balance = balance + 10 WHERE id = 2")
            await asyncio.sleep(0.02)
            await conn.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            return "b"

        try:
            (result_a, report_a), (result_b, report_b) = await asyncio.gather(
                lockguard.retry_transaction(a, body_a, base_delay=0.02, jitter=0),
                lockguard.retry_transaction(b, body_b, base_delay=0.02, jitter=0))
            return result_a, report_a, result_b, report_b
        finally:
            await a.close()
            await b.close()

    result_a, report_a, result_b, report_b = asyncio.run(scenario())
    assert (result_a, result_b) == ("a", "b")
    attempts = sorted([report_a.attempts, report_b.attempts])
    assert attempts == [1, 2]
    assert sorted(report_a.sqlstates + report_b.sqlstates) == ["40P01"]
    assert asyncio.run(balances(cluster)) == [80, 120, 100]


def test_live_lock_timeout_is_raised_not_retried(cluster):
    async def scenario():
        await reset(cluster)
        holder = await asyncpg.connect(cluster.uri())
        waiter = await asyncpg.connect(cluster.uri())
        try:
            await holder.execute("BEGIN")
            await holder.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            await waiter.execute(f"SET deadlock_timeout = '{DEADLOCK_TIMEOUT}'")

            async def body(conn):
                await conn.execute("SET LOCAL lock_timeout = '60ms'")
                await conn.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
                return "never"

            try:
                await lockguard.retry_transaction(waiter, body, jitter=0)
                return None, None
            except Exception as exc:  # noqa: BLE001
                return exc, lockguard.classify(exc)
        finally:
            await holder.execute("ROLLBACK")
            await holder.close()
            await waiter.close()

    error, verdict = asyncio.run(scenario())
    assert isinstance(error, asyncpg.exceptions.LockNotAvailableError)
    assert error.sqlstate == "55P03" and verdict.kind == "lock_timeout" and verdict.retry is False


def test_live_cancellation_rolls_back_and_leaves_the_connection_clean(cluster):
    async def scenario():
        await reset(cluster)
        conn = await asyncpg.connect(cluster.uri())
        started = asyncio.Event()

        async def body(c):
            await c.execute("UPDATE accounts SET balance = balance - 10 WHERE id = 1")
            started.set()
            await asyncio.sleep(60)

        try:
            task = asyncio.create_task(lockguard.retry_transaction(conn, body, jitter=0))
            await started.wait()
            await asyncio.sleep(0.05)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            balance = await conn.fetchval("SELECT balance FROM accounts WHERE id = 1")
            return conn.is_in_transaction(), balance
        finally:
            await conn.close()

    in_transaction, balance = asyncio.run(scenario())
    assert in_transaction is False
    assert balance == 100
