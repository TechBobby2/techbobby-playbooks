"""A live re-run of the guard, timeout and pool conditions on a throwaway PostgreSQL cluster."""
from __future__ import annotations

import asyncio
import platform
import time
import weakref

import asyncpg
import connbusy
import pgprobe
import pytest

GUARD = "cannot perform operation: another operation is in progress"


def on_recorded_host() -> bool:
    """True only on the VM the recorded numbers were taken on (kernel release of the record)."""
    return platform.release() == "6.12.123-guest-1.2"


@pytest.fixture(scope="module")
def dsn():
    try:
        pgprobe.bin_dir()
    except SystemExit as exc:
        pytest.skip(f"no PostgreSQL server binaries on this machine: {exc}")
    with pgprobe.Cluster("tests-live") as cluster:
        yield cluster.uri()


def test_guard_on_one_connection_live(dsn):
    async def scenario():
        conn = await asyncpg.connect(dsn)
        try:
            results = await asyncio.gather(*[
                conn.fetchval(f"SELECT {i} FROM (SELECT pg_sleep(0.05)) AS s")
                for i in range(5)], return_exceptions=True)
            ok = [item for item in results if not isinstance(item, Exception)]
            errors = [item for item in results if isinstance(item, Exception)]
            after = await conn.fetchval("SELECT 1")
            return ok, errors, after
        finally:
            await conn.close()

    ok, errors, after = asyncio.run(scenario())
    assert len(ok) == 1 and ok[0] == 0
    assert len(errors) == 4
    assert all(isinstance(error, asyncpg.InterfaceError) for error in errors)
    assert all(str(error) == GUARD for error in errors)
    assert all(not hasattr(error, "sqlstate") for error in errors)
    assert after == 1


def test_pool_level_gather_and_release_messages_live(dsn):
    async def scenario():
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=2)
        try:
            values = await asyncio.gather(
                pool.fetchval("SELECT 'a' FROM (SELECT pg_sleep(0.02)) AS s"),
                pool.fetchval("SELECT 'b' FROM (SELECT pg_sleep(0.02)) AS s"))
            conn = await pool.acquire()
            await pool.release(conn)
            try:
                await conn.fetchval("SELECT 1")
                released = None
            except asyncpg.InterfaceError as exc:
                released = str(exc)
            return values, released
        finally:
            await pool.close()

    values, released = asyncio.run(scenario())
    assert values == ["a", "b"]
    assert released == ("cannot call Connection.fetchval(): connection has been released back "
                        "to the pool")


def test_timeout_inside_transaction_live(dsn):
    async def scenario():
        conn = await asyncpg.connect(dsn)
        try:
            inside = None
            async with conn.transaction():
                try:
                    await conn.fetchval("SELECT pg_sleep(0.5)", timeout=0.05)
                except TimeoutError:
                    pass
                try:
                    await conn.fetchval("SELECT 1")
                except asyncpg.InFailedSQLTransactionError as exc:
                    inside = exc.sqlstate
            after = await conn.fetchval("SELECT 1")
            return inside, after
        finally:
            await conn.close()

    inside, after = asyncio.run(scenario())
    assert inside == "25P02"
    assert after == 1


def test_release_while_busy_live(dsn):
    async def scenario():
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1)
        try:
            conn = await pool.acquire()
            task = asyncio.create_task(conn.fetchval("SELECT pg_sleep(0.3)"))
            await asyncio.sleep(0.05)
            release_error = None
            try:
                await pool.release(conn)
            except asyncpg.InterfaceError as exc:
                release_error = str(exc)
            task_error = None
            try:
                await task
            except asyncpg.exceptions.ConnectionDoesNotExistError as exc:
                task_error = exc.sqlstate
            async with pool.acquire(timeout=5) as fresh:
                after = await fresh.fetchval("SELECT 1")
            return release_error, task_error, after
        finally:
            await pool.close()

    release_error, task_error, after = asyncio.run(scenario())
    assert release_error == GUARD
    assert task_error == "08003"
    assert after == 1


def test_one_at_a_time_live(dsn):
    async def scenario():
        conn = await asyncpg.connect(dsn)
        try:
            async def task(index: int):
                async with connbusy.one_at_a_time(conn):
                    return await conn.fetchval(
                        "SELECT $1::text FROM (SELECT pg_sleep(0.02)) AS s", f"task-{index}")

            return await asyncio.gather(*[task(i) for i in range(5)])
        finally:
            await conn.close()

    values = asyncio.run(scenario())
    assert values == [f"task-{i}" for i in range(5)]


def test_one_at_a_time_on_pool_proxy_live(dsn):
    async def scenario():
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1)
        try:
            proxy = await pool.acquire()
            weak = None
            try:
                weakref.ref(proxy)
            except TypeError as exc:
                weak = str(exc)

            async def task(index: int):
                async with connbusy.one_at_a_time(proxy):
                    return await proxy.fetchval(
                        "SELECT $1::text FROM (SELECT pg_sleep(0.02)) AS s", f"task-{index}")

            values = await asyncio.gather(*[task(i) for i in range(5)])
            pinned = len(connbusy._PINNED)
            await pool.release(proxy)
            return values, weak, pinned
        finally:
            await pool.close()

    values, weak, pinned = asyncio.run(scenario())
    assert values == [f"task-{i}" for i in range(5)]
    assert weak == "cannot create weak reference to 'PoolConnectionProxy' object"
    assert pinned == 0


def test_one_at_a_time_on_pool_proxy_query_error_is_unchained_live(dsn):
    async def scenario():
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1)
        try:
            proxy = await pool.acquire()
            try:
                raised = None
                try:
                    async with connbusy.one_at_a_time(proxy):
                        await proxy.fetchval("SELECT 1/0")
                except asyncpg.PostgresError as exc:
                    raised = exc
                after = await proxy.fetchval("SELECT 1")
                pinned = len(connbusy._PINNED)
                return raised, after, pinned
            finally:
                await pool.release(proxy)
        finally:
            await pool.close()

    raised, after, pinned = asyncio.run(scenario())
    assert isinstance(raised, asyncpg.exceptions.DivisionByZeroError)
    assert str(raised) == "division by zero"
    assert raised.__context__ is None and raised.__cause__ is None
    assert after == 1 and pinned == 0


def test_cancel_then_await_and_next_query_live(dsn):
    async def scenario():
        conn = await asyncpg.connect(dsn)
        try:
            task = asyncio.create_task(conn.fetchval("SELECT pg_sleep(1)"))
            await asyncio.sleep(0.05)
            task.cancel()
            started = time.perf_counter()
            cancelled = False
            try:
                await task
            except asyncio.CancelledError:
                cancelled = True
            await_ms = (time.perf_counter() - started) * 1000.0
            cancelling = conn._protocol._is_cancelling()
            first = await conn.fetchval("SELECT 1")
            still = conn._protocol._is_cancelling()
            second = await conn.fetchval("SELECT 1")
            return cancelled, cancelling, first, still, second, await_ms
        finally:
            await conn.close()

    cancelled, cancelling, first, still, second, await_ms = asyncio.run(scenario())
    assert cancelled is True and cancelling is True
    assert first == 1 and still is False and second == 1
    if on_recorded_host():
        # 0.41 ms median on the recorded host: the await returns before the server acknowledges.
        assert await_ms < 100.0


def test_four_source_texts_live(dsn):
    async def scenario():
        messages = {}
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=1)
        conn = await pool.acquire()
        closing = asyncio.create_task(pool.close())
        await asyncio.sleep(0.05)
        try:
            await pool.acquire()
            messages["pool-closing"] = None
        except asyncpg.InterfaceError as exc:
            messages["pool-closing"] = str(exc)
        await pool.release(conn)
        await closing

        conn = await asyncpg.connect(dsn)
        stmt = await conn.prepare("SELECT 1")
        await conn.close()
        try:
            await stmt.fetch()
            messages["underlying-closed"] = None
        except asyncpg.InterfaceError as exc:
            messages["underlying-closed"] = str(exc)

        async def slow_init(con):
            await asyncio.sleep(0.05)

        pool = asyncpg.pool.Pool(
            dsn, init_size=1, min_size=1, max_size=1, max_queries=50000,
            max_inactive_connection_lifetime=300.0, loop=asyncio.get_running_loop(),
            connection_class=asyncpg.Connection, record_class=asyncpg.Record, init=slow_init)
        first = asyncio.ensure_future(pool)
        await asyncio.sleep(0.01)
        try:
            await pool
            messages["pool-initializing"] = None
        except asyncpg.InterfaceError as exc:
            messages["pool-initializing"] = str(exc)
        await first
        await pool.close()

        conn = await asyncpg.connect(dsn)
        try:
            try:
                await conn.cursor("SELECT 1")
                messages["cursor-state"] = None
            except asyncpg.exceptions.NoActiveSQLTransactionError as exc:
                messages["cursor-state"] = (str(exc), exc.sqlstate)
        finally:
            await conn.close()
        return messages

    messages = asyncio.run(scenario())
    assert messages["pool-closing"] == "pool is closing"
    assert messages["underlying-closed"] == (
        "cannot call PreparedStatement.fetch(): the underlying connection is closed")
    assert messages["pool-initializing"] == "pool is being initialized in another task"
    assert messages["cursor-state"] == (
        "cursor cannot be created outside of a transaction", "25P01")
