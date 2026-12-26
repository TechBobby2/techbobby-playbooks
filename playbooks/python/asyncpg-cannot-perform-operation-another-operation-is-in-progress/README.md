# asyncpg: cannot perform operation: another operation is in progress — one Connection, one statement at a time

One message, two guards inside asyncpg, and a connection that is not broken. This playbook
measures a Python stack on one asynchronous driver: 16 concurrency cells on one Connection
(gathers of 2, 3, 5, 10 and 20 callers, 9 call forms, a cursor fetch, transaction() BEGIN and a
5-caller INSERT counter), 9 cancellation and timeout cells, 11 pool cells, 4 text cells, 22
latency cells x 5 sessions x 5 runs, 6 timing cells x 5 sessions x 9 rounds, 18 layer cells (the
traceback's innermost frame for eleven call pairs, execute() with and without arguments, and the
pool release reset), 2 proxy-lock cells (one_at_a_time() on a pool proxy and on connect(), and the
v2 TypeError), 2 proxy-context cells (a query error raised inside one_at_a_time() on a pool
proxy), 25 cancel-wait runs, and the connbusy.py module with the two quick-fix snippet scripts,
plus 38 quotations (8 documentation passages and 30 source lines) verified against the saved
copies. All on Linux 6.12.123-guest-1.2 (x86_64) with glibc 2.41 and CPython 3.12.16, every cell
repeated 5 times unless stated, against PostgreSQL 16.2 (pgserver 0.1.4) and asyncpg 0.32.0 on
loopback. `sandbox/connbusy.py` names the connection error from its text, says whether the
connection can be reused, and serialises calls on one Connection with a per-connection lock. 41
pytest checks hold the records (31 replay, 10 live).

## Short answer

- **The message is asyncpg's own guard, not the server's.** `InterfaceError: cannot perform
  operation: another operation is in progress` has no SQLSTATE, is not a `PostgresError`, and is
  raised before any SQL when a second call meets one already in flight on the same Connection.
  In a gather cell one caller ran and the rest raised at once: the loser's median was 11.17 µs at
  2 callers, 2.16 µs at 5 and 1.49 µs at 20, against a 24.685 µs `SELECT 1` round trip. The
  first task in gather order won in 5 of 5 runs at every size, and the next `SELECT 1` answered 1
  after every cell. The INSERT counter recorded 1 row for 5 callers in 5 of 5 runs.
- **Two guards raise the same text.** `_Atomic.__enter__` (connection.py:2704) answers `fetchval`,
  `fetch`, `fetchrow`, `execute` with arguments and `executemany`; `Protocol._check_state`
  (protocol.pyx:737) answers `execute()` without arguments, the transaction `BEGIN`, a cursor
  fetch and the pool reset, which skip `_Atomic`. The traceback's innermost frame names the
  guard: 7 of the 11 call pairs raised at `_Atomic.__enter__`, 4 at `Protocol._check_state`
  (execute() without arguments in either position, cursor fetch, transaction BEGIN). Those four
  are the slow rows, 56.17 to 83.40 µs against 31.78 to 41.56 µs, because the protocol call
  awaits `_wait_for_cancellation()` before the check.
- **A cancelled task returns first; the wait lands on the next query.** `await task` returned
  `CancelledError` in 0.41 ms while `_is_cancelling()` was still true in 25 of 25 runs; the next
  `SELECT 1` then took 1.45 ms against a 29.66 µs baseline and the call after it 72.43 µs. A
  1 ms yield instead of the await puts the same wait on the next call, 0.44 ms. A tight retry
  loop never yields: 47,837 InterfaceError attempts in 50.0 ms, all refused.
- **All three timeout spellings raise TimeoutError and leave the connection ready.** `wait_for`,
  `timeout=` and `asyncio.timeout` at 0.1 s fired at 100.61, 100.82 and 100.53 ms, and the next
  `SELECT 1` answered in 1.63, 1.38 and 1.28 ms (the cancellation acknowledgement). Inside
  `async with conn.transaction()` the next statement met `InFailedSQLTransactionError` 25P02
  until the block rolled back.
- **The pool moves the failure to the block's edges.** `pool.fetchval()` gives each call its own
  connection, so the pool-level gather ran in 151.48 ms at the default size and 302.70 ms at
  `max_size=1`. `pool.release(conn)` while a query is in flight raised InterfaceError at 1.13 ms
  and the pool terminated the connection under the query (08003). A proxy used after its block
  raised `cannot call Connection.fetchval(): connection has been released back to the pool` at
  4.23 µs. `pool.acquire(timeout=0.1)` with the only connection held raised TimeoutError at
  100.29 ms.
- **`one_at_a_time()` serialises one Connection and survives a pool proxy.** Five tasks that
  share an acquired proxy all ran in 254.1 ms (5 ok, 0 errors), the same five on
  `asyncpg.connect()` in 254.0 ms. A PoolConnectionProxy cannot be weak-referenced (TypeError:
  cannot create weak reference to 'PoolConnectionProxy' object), so its lock is kept in a plain
  table while a caller is inside or waiting. A query error raised inside the block on a proxy
  (SELECT 1/0, DivisionByZeroError) carried that TypeError as `__context__` in 5 of 5 runs while
  the yield sat inside the except branch; after the fix the error arrives with no context.

## What it measured

| Layer | Condition | Measured result |
|---|---|---|
| 1 Connection, 2 callers | two `fetchval` on one Connection | 1 ok, 1 InterfaceError, median 11.17 µs |
| 1 Connection, 5 callers | same | 1 ok, 4 InterfaceError, median 2.16 µs, next SELECT 1 = 1 |
| 1 Connection, 20 callers | same | 1 ok, 19 InterfaceError, median 1.49 µs, winner index 0 in 5/5 |
| 11 call pairs | second call while first in flight | InterfaceError in all; 7 `_Atomic.__enter__`, 4 `Protocol._check_state` |
| transaction BEGIN | `async with conn.transaction()` while a fetchval sleeps | InterfaceError at 93.63 µs from `Protocol._check_state` |
| cursor fetch in flight | `conn.fetchval()` during `cursor.fetch(1)` | InterfaceError at 78.94 µs from `Protocol._check_state` |
| task cancelled | `await task` then `SELECT 1` | await 0.41 ms; next 1.45 ms; baseline 29.66 µs; cancelling flag true 25/25 |
| task cancelled | 1 ms yield then `SELECT 1` | 0.44 ms; cancelling flag true 25/25 |
| task cancelled, no await | immediate call / 1 ms poll / busy loop | InterfaceError 32.99 µs / 1 error then ok on attempt 2 / 47,837 errors in 50.0 ms |
| timeout=0.1 / wait_for / asyncio.timeout | next `SELECT 1` | TimeoutError 100.82 / 100.61 / 100.53 ms; next ok 1.38 / 1.63 / 1.28 ms |
| timeout or cancel inside transaction | next statement | InFailedSQLTransactionError 25P02; after rollback ok |
| pool.release(conn) while busy | release + in-flight query | release InterfaceError 1.13 ms; task ConnectionDoesNotExistError 08003 |
| proxy after release / block exit with task | `fetchval` / awaited task | InterfaceError 4.23 µs / 20.88 µs |
| pool-level gather | default pool / max_size 1 | 151.48 ms / 302.70 ms, both results |
| pool.acquire(timeout=0.1) | only connection held | TimeoutError at 100.29 ms |
| other four texts | pool closing, underlying closed, pool initializing, cursor outside tx | 5 of 5 identical each |
| one_at_a_time() | 5 tasks x 50 ms sleep on proxy / connect | 254.1 ms (5 ok) / 254.0 ms (5 ok) |
| one_at_a_time() on proxy | query error inside the block | v3 `__context__` TypeError 5/5; fixed: None 5/5 |

Timing per call (median, 5 sessions x 9 rounds): SELECT 1 round trip 24.684 µs, second
concurrent call 13.030 µs, `pool.fetchval('SELECT 1')` 74.430 µs, `one_at_a_time()` 1.789 µs,
`connbusy.classify()` 0.390 µs, `connbusy.explain()` 1.329 µs.

## Run it

    python3 -m pytest tests -q      # 41 checks: the module, every recorded cell, the
                                    # quotations, and a live re-run on a throwaway cluster
    python3 probes/00_download_sources.py  # fetch docs and copy asyncpg sources
    python3 probes/01_host.py       # interpreter, server, driver versions and defaults
    python3 probes/02_collision.py  # 16 concurrency cells on one Connection
    python3 probes/03_cancel.py     # 9 cancellation and timeout cells
    python3 probes/04_pool.py       # 11 pool cells
    python3 probes/05_others.py     # 4 cells: the four source-only texts called for real
    python3 probes/06_sources.py    # verify 38 quotations (8 docs + 30 source)
    python3 probes/07_module.py     # connbusy.py CLI, classifications and one_at_a_time demo
    python3 probes/08_quickfix.py   # the five shell checks, replayed 5 times each
    python3 probes/10_snippets.py   # the two quick-fix snippets, 5 runs each
    python3 probes/12_timing.py     # 6 timing cells x 5 sessions x 9 rounds
    python3 probes/14_spread.py     # 22 latency cells x 5 sessions x 5 runs
    python3 probes/15_layers.py     # 18 layer cells: which function raised
    python3 probes/16_proxy_lock.py # 2 proxy-lock cells: v2 TypeError and the fixed lock
    python3 probes/17_cancel_wait.py  # cancel wait, 5 sessions x 5 runs
    python3 probes/18_proxy_context.py  # 2 proxy-context cells: the __context__ v3 chained

Requirements: Linux x86-64, CPython 3.12, pytest 8.3.4, asyncpg 0.32.0 and pgserver 0.1.4 (the
PostgreSQL 16.2 binaries the live tests start as a private cluster). The server binaries are
taken from `$PG_BIN`, `pg_ctl` on `PATH`, or the pgserver wheel; without them the 10 live tests
are skipped and the 31 replay checks pass. `results/13_preexisting.json` is the overlap check
against the published posts; its probe is not part of this folder because it reads the site's
WordPress credential from the environment.

## Diagnose it

`sandbox/connbusy.py` is standard library only:

    import connbusy
    connbusy.classify("cannot perform operation: another operation is in progress")  # another-operation
    connbusy.explain(exc)                    # dict: kind, where, retry_same_connection, action
    connbusy.explain(exc, context="release") # same text met inside pool.release(): retry False
    async with connbusy.one_at_a_time(conn): # per-Connection lock (also for a pool proxy)
        await conn.fetchval("SELECT 1")

    $ python3 sandbox/connbusy.py
    another-operation: cannot perform operation: another operation is in progress
    released: cannot call Connection.fetchval(): connection has been released back to the pool
    invalid-release: Pool.release() received invalid connection: <PoolConnectionProxy ...> is not a member of this pool
    closed: connection is closed

`classify()` matches the measured message fragments in order; `classify_error(exc)` handles
`asyncio.CancelledError` and `TimeoutError` by type before the text, then the SQLSTATE (25P02,
08003, any other -> server). `explain(exc, context="release")` returns
`retry_same_connection: False` for the same guard text met inside `pool.release()`, where the
pool terminated the connection, and plain `explain(exc)` keeps True for a statement collision.
`one_at_a_time(conn)` holds a per-Connection `asyncio.Lock` in a WeakKeyDictionary; a
PoolConnectionProxy has no `__weakref__`, so its lock is kept in a plain table while a caller is
inside or waiting and dropped when the last leaves. The yield sits after the except branch so a
query error inside the block reaches the caller with no TypeError chained, and the lock is not
re-entrant: do not nest the block on one Connection. The CLI prints the four measured messages
classified, or takes `--text` and `--json`. `sandbox/snippet_before.py` and
`sandbox/snippet_after.py` are the same 22-line script with `asyncpg.connect` and
`asyncpg.create_pool`, the single line that differs (line 8).

## What it cannot tell you

- **One host, one PostgreSQL 16.2 release, one asyncpg 0.32.0 release, loopback only.** No TLS, a
  network hop, PgBouncer, psycopg or SQLAlchemy wrappers, uvloop, Windows or macOS, several
  processes sharing a connection, or production load.
- **The microsecond medians move with the event loop.** The 22 latency cells are a spread pass
  over 5 fresh sessions of 5 runs; a single cell's median can move between sessions.
- **A documentation or source quotation is not a measurement.** Every number comes from the
  recorded JSON under `results/`; `sources/` holds the saved pages and source lines with sha256
  in `sources/downloads.json`.
- **The recorded numbers were taken on Linux 6.12.123-guest-1.2 with glibc 2.41.** The one live
  timing bound (the cancelled await returns before the server acknowledges) is asserted only when
  `platform.release()` matches that host; on other hosts the live tests check types and messages
  only.

Article: <https://techbobby.com/asyncpg-cannot-perform-operation-another-operation-is-in-progress/>
