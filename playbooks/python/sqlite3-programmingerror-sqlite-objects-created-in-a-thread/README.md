# sqlite3.ProgrammingError: SQLite objects created in a thread — which calls raise and the three fixes

A `sqlite3` connection records the thread that opened it, and a call from another thread raises
`ProgrammingError` naming both thread ids. On CPython 3.12.16 with SQLite 3.46.1 (Linux kernel
6.12.123-guest-1.2, x86_64, 4 CPUs, glibc 2.41) this playbook measures which calls raise and what
`check_same_thread=False` costs.

- **Experiment A**: 25 sqlite3 operations x 5 fresh child processes = 125 runs. 18 raised
  `ProgrammingError: SQLite objects created in a thread can only be used in that same thread.
  The object was created in thread id <created> and this is thread id <this>.` and 7 passed
  (the plain reads `in_transaction`, `total_changes`, `isolation_level`, `cursor.description`,
  `cursor.rowcount`, assigning `row_factory`, and `interrupt()`); all 25 cells identical.
- **Experiment B**: 10 shared-connection scenarios x 5 fresh child processes = 50 runs, all 10
  scenarios identical. With `check_same_thread=False`, two event-ordered threads share one
  implicit transaction: one thread's `commit()` commits the other's insert, its `rollback()`
  discards it, a nested `BEGIN` raises `cannot start a transaction within a transaction`, and a
  second thread sees the first thread's cursor result set. With `isolation_level=None` the
  rollback does nothing. A lock around the connection and one connection per thread restore
  isolation.
- **Experiment C**: 7 FastAPI layouts behind a real uvicorn 0.54.0 server on 127.0.0.1, 50 runs
  (6 layouts x 5, the unlocked `shared_flag` layout 20) and 1,000 requests. The module-level
  connection answered all 20 requests with 500; the unlocked shared connection failed 62 of
  its 320 concurrent requests (19.4%; 0-8 per run, median 3.0), 18 of 20 runs had at least one
  500, and 3 of 20 runs ended with 19 rows instead of 20. The `locked`, `thread_local`,
  `per_request`, `dependency` and `aiosqlite` layouts answered every request; the `yield`
  dependency and its endpoint ran on different AnyIO worker threads in 4 of 5 runs.
- **Experiment D**: 6 connection layouts x 1,000 calls x 5 reps = 30,000 calls: 0.0088 ms per
  call on one reused connection, 0.0112 ms with four threads under a lock, 0.0146 ms with one
  connection per thread, and 0.0914 ms for `connect()` + `close()` per call on one thread
  (10.4x the reused baseline). Probe 12 (`results/12_busy.json`) on four writing threads: at
  `sqlite3.connect()`'s default 5 s timeout 0 of 5,000 calls raised `database is locked`, at
  0.05 s two did, and at `timeout=0` a median run lost 696 of its 1,000 calls (69.6%, range
  690-733), 2,671 of the 3,519 locks at the `INSERT`, 830 at `commit` and 18 at the read.
- **Experiment E** (`probes/13_autocommit.py`): one shared `check_same_thread=False` connection
  with `isolation_level=None` and no lock, 2, 4 and 8 threads x 300 single-statement INSERTs x
  5 fresh processes = 30 runs, 42,000 INSERTs. At the Python 3.12 default
  `cached_statements=128` there were 23 `InterfaceError: bad parameter or other API misuse`
  errors in 11 of 15 runs (3 at 2 threads, 9 at 4, 11 at 8), and 6 calls that returned success
  had another thread's value stored in their place (3 of 5 runs at 2 threads, 2 of 5 at 8; 6
  duplicates, 6 missing values; e.g. `0:60` stored twice while `1:138` was missing). At
  `cached_statements=0` all 15 runs had 0 errors, 0 lost values and 0 duplicates and were
  identical per cell. The shared statement cache is the observed difference; the cause was not
  proven beyond the cache contrast.
- **Quick fix** (`probes/06_quickfix.py`): changing line 14 of the 32-line
  `sandbox/snippet_before.py` to pass `check_same_thread=False` takes it from exit 1 to exit 0;
  the trap layout still exits 0 with `rows=2` after the other thread's rollback discarded the
  insert.
- **Module** (`sandbox/threadsafe_sqlite.py`): 58 checks x 5 fresh interpreters = 290 check
  runs, 58 of 58 as expected and identical; five stress processes of 30 rounds x 4 threads x 100
  operations (12,000 calls per process, 60,000 calls) finished with 0 errors in a median of
  1,061.6 ms (1,023.4-1,157.8). 18 edge cases x 5 = 90 runs, all 18 identical. 24 quotations
  (16 documentation passages and 8 CPython v3.12.16 source ranges) verified verbatim against
  `sources/`, and 8 of 8 files byte-identical to the live copies. The pytest suite is 47 checks:
  19 replay checks and 28 module checks.

Article: <https://techbobby.com/sqlite3-programmingerror-sqlite-objects-created-in-a-thread/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    47 passed

CPython 3.12 with pytest 8.3.4 only; the 28 module checks create temporary SQLite files and
threads in-process, and no test opens a socket or starts a server. `probes/` holds the harness
that wrote every record and is not run in CI: the FastAPI layouts need fastapi 0.162.7,
uvicorn 0.54.0, httpx 0.28.1 and aiosqlite 0.22.1. `probes/10_preexisting.py` is not shipped here
because it reads a snapshot of the blog's REST API listing kept outside the repository; its
record `results/10_preexisting.json` is shipped because a test reads it. `probes/11_upstream.py`
downloads the public documentation pages and CPython sources to re-check the saved quotations,
so it needs network access.

## Expected output

    $ python3 sandbox/snippet_before.py
    ProgrammingError: SQLite objects created in a thread can only be used in that same thread
    $ echo $?
    1

    $ python3 sandbox/snippet_after.py
    rows=2 thread=worker-1
    $ echo $?
    0

`sandbox/snippet_before.py` seeds a temporary file database with two rows in the main thread,
opens `sqlite3.connect(db)` there, and has a thread named `worker-1` run `count(*)` on that
connection. `sandbox/snippet_after.py` changes line 14 of the same 32-line file to
`sqlite3.connect(db, check_same_thread=False)`. `sandbox/snippet_locked.py` (a flagged
connection behind `threading.Lock`) and `sandbox/snippet_threadlocal.py` (one connection per
thread in `threading.local()`) each exit 0 and print `rows=4`. `sandbox/snippet_trap_unlocked.py`
shows why the flag alone is not a fix: thread B's `rollback()` discards thread A's insert and
the script exits 0 having printed `rows=2`.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_ops.json`) | 25 operations x 5 fresh child processes = 125 runs | 25 of 25 cells identical; 18 raised `ProgrammingError` with the same message and two thread ids (`execute`, `executemany`, `executescript`, `cursor`, `cursor_execute`, `cursor_fetchone`, `cursor_next`, `cursor_close`, `commit`, `rollback`, `close`, `create_function`, `create_aggregate`, `set_authorizer`, `set_progress_handler`, `backup`, `blobopen`, `iterdump`); the 7 that passed were `in_transaction` (False), `total_changes` (0), `isolation_level` (`''`), `cursor.description` (`id, name`), `cursor.rowcount` (-1), assigning `row_factory`, and `interrupt()` |
| Experiment B (`results/03_shared.json`) | 10 scenarios x 5 fresh child processes = 50 runs | 10 of 10 identical; cross-thread write `rows=3`, commit commits the other's insert (`rows=4`), rollback undoes it (`rows=2`), nested `BEGIN` raises `OperationalError: cannot start a transaction within a transaction`, `isolation_level=None` rollback `rows=3`, a shared cursor hands the first thread the second thread's result, `with conn:` commits on another thread's commit and leaves `rows=4` after a raise, lock and thread-local controls `rows=4` and isolate the uncommitted row |
| Experiment C (`results/04_patterns.json`) | 7 layouts under uvicorn on 127.0.0.1 x 5 runs (the unlocked `shared_flag`: 20) = 50 runs, 1,000 requests | `module_conn` 500 on all 20 requests and 0 rows written; `shared_flag` 62 of 320 concurrent requests failed (19.4%, median 3.0 per run, range 0-8; 18 of 20 runs had at least one 500) with 53 `TypeError`, 6 `OperationalError`, 1 `DatabaseError`, 1 `IndexError`, 1 `SystemError`; 17 of 20 runs ended with 20 rows and 3 with 19; `locked`, `thread_local`, `per_request`, `dependency` and `aiosqlite` returned 16 of 16 concurrent 200 and wrote 20 rows in every run; the `yield` dependency and endpoint ran on different worker threads in 4 of 5 runs; `aiosqlite` 0.22.1 served all 20 requests on the event loop thread with the connection on aiosqlite's own thread |
| Experiment D (`results/05_cost.json`) | 6 layouts x 5 reps x 1,000 calls = 30,000 calls on a WAL file database with `synchronous=NORMAL` | median ms per call: `single_shared` 0.0088, `shared_locked_4` 0.0112, `thread_local_4` 0.0146, `pool_queue_4` 0.0156, `connect_per_call_4` 0.0604, `connect_per_call_1` 0.0914; the lock adds 0.0024 ms per call and connect + close adds 0.0826 ms |
| Write contention (`results/12_busy.json`) | per-request connect/insert/commit/count/close on 4 threads, 1,000 calls per run x 5 runs per timeout | default 5 s: 0 of 5,000 calls raised `database is locked`; 0.05 s: 2; `timeout=0`: median 696 of 1,000 lost (69.6%, range 690-733), 2,671 locks at the INSERT, 830 at commit, 18 at the read; a locked call does not always undo its row |
| Experiment E (`results/13_autocommit.json`) | 6 cells (2, 4, 8 threads x `cached_statements` 128 and 0) x 5 fresh processes = 30 runs, 42,000 INSERTs | `cached_statements=128`: 23 `InterfaceError` in 11 of 15 runs (3 at 2 threads, 9 at 4, 11 at 8) and 6 successful calls stored another thread's value (3 of 5 runs at 2 threads, 2 of 5 at 8); `cached_statements=0`: all 15 runs 0 errors, 0 lost values, 0 duplicates |
| Quick fix (`results/06_quickfix.json`) | 5 layouts x 5 fresh interpreters = 25 runs | before exit 1 prints `ProgrammingError: SQLite objects created in a thread can only be used in that same thread`; after exit 0 prints `rows=2 thread=worker-1`; locked and thread-local print `rows=4`; the unlocked trap exits 0 with `rows=2`; 5 of 5 identical in each layout |
| Module (`results/08_module.json`) | `sandbox/threadsafe_sqlite.py` 58 checks x 5 fresh interpreters = 290 check runs, plus five stress processes | 58 of 58 as expected, 58 identical; stress 30 rounds x 4 threads x 100 operations per process (60,000 calls), 0 errors, median 1,061.6 ms (1,023.4-1,157.8) |
| FastAPI dependency (`results/14_fastapi_dep.json`) | `sandbox/snippet_fastapi_dep.py` against an empty directory through TestClient | two POSTs 200, GET 200, rows `[[1, "alpha"], [2, "beta"]]`; the table is created on import with `CREATE TABLE IF NOT EXISTS items` (the `aiosqlite` layout is the seventh row of Experiment C) |
| Edge cases (`results/09_edges.json`) | 18 cases x 5 fresh interpreters = 90 runs | 18 of 18 identical, including `interrupt()` from another thread allowed, entering `with conn:` in the main thread and exiting in the worker raising `ProgrammingError: thread_affinity`, and `execute` after `close()` classified `closed_object` |
| Sources (`results/07_sources.json`, `results/11_upstream.json`) | 16 documentation passages (Python 3.12 sqlite3 and threading, FastAPI, SQLite threadsafe, SQLAlchemy SQLite dialect) and 8 CPython v3.12.16 source ranges | 24 of 24 verified verbatim against `sources/`; 8 of 8 files byte-identical to the live copies and 24 of 24 quotations present |

## Read an error you already have

`sandbox/threadsafe_sqlite.py` is one standard-library module.

- `is_thread_affinity(exc)` is true for the `sqlite3.ProgrammingError` that carries the
  `SQLite objects created in a thread` message; `thread_ids(exc)` returns the creating and
  calling thread ids from the message, or `None`.
- `classify(exc)` maps an exception to one tag: `thread_affinity`, `closed_object`,
  `recursive_cursor`, `transaction_state`, `database_locked`, `api_misuse` or `other`.
- `ThreadLocalConnection(path, **kwargs)` keeps one connection per thread in a weak-referenced
  slot, so the connection closes when its thread ends (`open_count()` reports the live ones).
  `close_all()` closes the live connections and bumps a generation counter so the next call
  reopens; call it only at shutdown or while the pool is idle, because a call during another
  thread's transaction closes that connection and SQLite rolls back the rows in progress.
- `LockedConnection(path, **kwargs)` shares one flagged connection behind a
  `threading.RLock`: `query()` returns a materialised list, `run()` returns the row count inside
  the lock, and `transaction()` holds the lock from first statement to commit or rollback.
- `transaction()` nests with a depth counter and `SAVEPOINT`s in both classes: an inner block
  rolls back only its own work, `run()` inside an open transaction does not commit it, a
  failed outermost `commit()` is rolled back before the error is re-raised, and an inner block
  issues `ROLLBACK TO` and `RELEASE` only while the transaction is still open, so a statement
  such as `INSERT OR ROLLBACK` keeps its own `UNIQUE constraint failed` error instead of a
  masking `no such savepoint`. Both constructors raise `ValueError` for `autocommit=True`,
  because `rollback()` does nothing in that mode. `connect(path, mode)` returns either class.

## What it cannot tell you

- One Linux host (kernel 6.12.123-guest-1.2, x86_64, 4 CPUs, glibc 2.41), one CPython build
  (3.12.16) and one SQLite build (3.46.1, `THREADSAFE=1`, `MUTEX_PTHREADS`). Not measured:
  Windows, macOS, Python 3.13 or the free-threaded build, PyPy, SQLAlchemy or SQLModel
  sessions, `aiosqlite` with a connection per request, Django, Flask, `async def` endpoints
  with plain `sqlite3`, gunicorn multi-worker processes, more than 8 client threads or more
  than 16 concurrent requests, shared-cache `:memory:` URIs, a process crash under the
  unlocked shared connection, and disk-full behaviour.
- Five runs per cell are five runs (twenty for the unlocked shared layout in Experiment C);
  the failure and loss counts are ranges across those runs, not rates. Experiment E held the
  connection and thread counts fixed per cell and varied only `cached_statements`; it does not
  identify the mechanism inside the C statement cache.
- Timings are wall time on a shared 4-CPU host, so the ratios are a direction, not a benchmark.
- Message strings are what this CPython build prints on this host after the two thread ids are
  replaced with `<created>` and `<this>`; other versions can reword them.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages
and the source line extracts under `sources/` are third-party material kept for quotation
checks, outside the MIT license; see the repository `THIRD_PARTY.md`.
