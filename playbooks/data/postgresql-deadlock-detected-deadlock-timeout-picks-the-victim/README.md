# PostgreSQL deadlock detected (40P01): deadlock_timeout times the abort

Six probes and a lockguard module against a private PostgreSQL 16.2 cluster on loopback: 19
cells with 5 runs each, six follow-up cells (a ring of four, 30 simultaneous runs, a
foreign-key cycle, a SKIP LOCKED queue and its control, the state after 40001) and a savepoint
lock probe.

## Short answer

- **PostgreSQL reports a deadlock when its detector runs, not when the cycle forms.** On
  PostgreSQL 16.2 the blocked backend whose `deadlock_timeout` check comes due first is aborted
  with SQLSTATE `40P01`, `deadlock detected`. In the opposite-order cell the abort came
  1,000.8 ms (1,000.7 to 1,016.4) after the first wait began, 900.5 ms after the second
  session closed the cycle (100 ms into the wait): the setting is a sampling interval, not a
  deadline.
- **The waiter whose check fires first is the usual victim.** The session that started waiting
  first was aborted in 5 of 5 runs; with both waits sent together either side won (b 4, a 1 in
  5 runs; a 13, b 17 in a 30-run sample at 1,000.7 ms median). With a 50 ms setting and the
  second waiter 100 ms late, the first check found no cycle and the second waiter's timer
  aborted its own transaction instead (victim b 5 of 5, at 151.4 ms).
- **The timer scales the abort, not the cycle.** A 50 ms setting aborted the victim at 50.7 ms,
  200 ms at 200.7 ms, the default 1s at 1,000.8 ms. A wait longer than the setting with no
  cycle is not an error: the detector ran, found no cycle, and the wait completed at 1,502.2 ms.
- **Four errors look like a deadlock and are not.**
  - `lock_timeout` cancels the waiting statement with `55P03` `canceling statement due to lock
    timeout` at 200.7 ms on a 200 ms setting, before the 1 s detector fires.
  - `NOWAIT` answers the same `55P03` at 0.3 ms with `could not obtain lock on row in relation
    "accounts"`. `SKIP LOCKED` does not wait and does not error: 4 workers drained 24 jobs in
    252.3 ms (250.0 to 253.8) with 4 in flight, against 988.6 ms (987.6 to 989.9) and 1 in
    flight with plain `FOR UPDATE`.
  - `statement_timeout` answers `57014` `canceling statement due to statement timeout` at
    300.6 ms with no cycle involved.
  - `REPEATABLE READ` waits for the other transaction's COMMIT and refuses the update with
    `40001` `could not serialize access due to concurrent update` at 301.1 ms; the same timing
    in `READ COMMITTED` waited and succeeded.
- **Every one of those leaves the transaction aborted (25P02) until `ROLLBACK`.** `40P01` and
  `40001` are the two states the server has already rolled the whole transaction back, so those
  two are safe to rerun as a whole transaction. `55P03` and `57014` only cancel the statement.
- **A SAVEPOINT does not let you retry in place.** `ROLLBACK TO SAVEPOINT` releases the locks
  taken after the savepoint and keeps the locks taken before it: after it, row 3 was free in
  5 of 5 runs while the row 1 lock still answered `55P03` and the other session stayed blocked
  until the full `ROLLBACK`.
- **`log_lock_waits` is off by default on PostgreSQL 16 and on from PostgreSQL 19.** With it on,
  the first LOG line arrived at 1,000.1 ms after the wait began (still waiting), the second at
  1,301.46 ms (acquired), and the deadlock line at 1,000.13 ms.

## What it measured

`deadlock_timeout` and the abort, 10 ms gap between the first and second waiter, 5 runs each:

| deadlock_timeout | Abort after the first wait (ms) | After the cycle closed (ms) | Victim |
|---|---|---|---|
| `50ms` | 50.7 (50.6 to 50.8) | 40.5 (40.4 to 40.6) | a, 5/5 |
| `200ms` | 200.7 (200.6 to 200.8) | 190.6 (190.4 to 190.6) | a, 5/5 |
| `1000ms (default)` | 1,000.8 (1,000.8 to 1,000.8) | 990.6 (990.6 to 990.7) | a, 5/5 |

The same cycle, five ways (100 ms gap unless noted, default 1 s timer, 5 runs each):

| Cell | Locks taken in order | Victim | Abort at (ms) |
|---|---|---|---|
| Two UPDATEs, opposite order | a: row 1, then row 2; b: row 2, then row 1 | a, 5/5 | 1,000.8 (1,000.7 to 1,016.4) |
| `SELECT ... FOR UPDATE`, opposite order | same rows with FOR UPDATE | a, 5/5 | 1,001.0 (1,000.9 to 1,001.1) |
| `pg_advisory_xact_lock` | a: 101, then 202; b: 202, then 101 | a, 5/5 | 1,000.8 (1,000.7 to 1,000.9) |
| Foreign-key check (FOR KEY SHARE) | a: KEY SHARE parent 2, then parent 1; b: UPDATE parent 1, then parent 2 | a, 5/5 | 1,000.8 (1,000.7 to 1,001.1) |
| A ring of three | a: 1 to 2, b: 2 to 3, c: 3 to 1, 50 ms apart | a, 5/5 | 1,000.8 (1,000.8 to 1,001.0) |

The ring of three printed 3 DETAIL lines, one per process; a ring of four aborted a in 5 of 5
runs at 1,000.9 ms (1,000.7 to 1,001.0) with 4 lines.

The controls: ordered updates (`id 1` before `id 2` on both sessions) waited 401.7 ms (401.6 to
401.8) and committed in 5 of 5 runs with no error; a 1,500 ms hold with no cycle let the waiter
complete at 1,502.2 ms with no error.

The look-alike cells (5 runs each, milliseconds from the blocking statement):

| Error text | SQLSTATE | Raised at (ms) | Leaves behind |
|---|---|---|---|
| `canceling statement due to lock timeout` (200 ms setting) | 55P03 | 200.7 (200.6 to 200.7) | transaction aborted (25P02) until ROLLBACK |
| `could not obtain lock on row in relation "accounts"` (NOWAIT) | 55P03 | 0.3 (0.3 to 0.3) | transaction aborted (25P02) |
| `canceling statement due to statement timeout` (300 ms setting) | 57014 | 300.6 (300.6 to 300.6) | transaction aborted (25P02) until ROLLBACK |
| `could not serialize access due to concurrent update` (REPEATABLE READ) | 40001 | 301.1 (301.1 to 302.4) | REPEATABLE READ waited for the COMMIT, then 40001 |
| no error: waited, then updated successfully (READ COMMITTED) | - | 301.1 (301.1 to 301.2) | READ COMMITTED re-read the row |

Savepoint cell and lock probe: the 40P01 inside a savepoint still leaves the transaction aborted
(25P02 in 5 of 5 runs). `ROLLBACK TO SAVEPOINT` released row 3 (balance 100) in 5 of 5 runs,
while row 1 taken before the savepoint still answered 55P03 in 5 of 5 runs and the other
session stayed blocked in 5 of 5 runs; after the full ROLLBACK the waiting UPDATE completed at
1,101.5 ms (1,101.3 to 1,101.9).

The retry pair, both units wrapped in `lockguard.retry_transaction` (max 4 attempts, 50 ms
base delay, no jitter): both committed in 5 of 5 runs, one side in 1 attempt and the other in 2
(3 in total), in 1,254.3 ms (1,254.1 to 1,254.6).

The server log: with `log_lock_waits = off` the default cluster wrote the victim's ERROR,
DETAIL (4 lines, including each process's statement), HINT, CONTEXT and STATEMENT, and no
waiting lines in 5 runs. With it on, the still-waiting line arrived at 1,000.1 ms (1,000.09 to
1,000.16), the acquired line at 1,301.46 ms (1,301.25 to 1,301.51), and the deadlock line at
1,000.13 ms (1,000.1 to 1,000.18).

## Classify your own error

`sandbox/lockguard.py` has four pieces:

- `sqlstate_of(exc)` reads the SQLSTATE from the exception or from the first exception in its
  `__cause__` / `__context__` chain that carries one.
- `classify(exc, retry_timeouts=False)` returns a `Verdict(sqlstate, kind, retry, reason)`:
  `40P01` deadlock and `40001` serialization_failure have `retry=True`; `55P03` lock_timeout and
  `57014` statement_timeout have `retry=False` unless `retry_timeouts=True`; `25P02`
  aborted_transaction is never retried.
- `backoff_delay(attempt, base=0.05, factor=3.0, cap=1.0, jitter=0.2)` is 0.05 s, 0.15 s,
  0.45 s, then capped at 1 s with ±20% jitter.
- `retry_transaction(conn, body, ...)` owns BEGIN and COMMIT, refuses a connection already in
  a transaction, rolls back after every failure and before a `BaseException` leaves the
  function, and retries only `Exception` on 40P01/40001 (and the timeouts when asked).

```
$ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import lockguard as lg
class E(Exception):
    def __init__(self, message, sqlstate): super().__init__(message); self.sqlstate = sqlstate
for state, message in (('40P01', 'deadlock detected'),
                       ('55P03', 'canceling statement due to lock timeout')):
    print(lg.classify(E(message, state)).kind, lg.classify(E(message, state)).retry)"
deadlock True
lock_timeout False
```

`sandbox/example_retry.py` wraps one transfer in `retry_transaction`: the body updates two rows
and raises nothing; the server's 40P01 ends the transaction and the wrapper runs the whole body
again.

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    74 passed

The tests read the recorded JSON under `results/` and check `lockguard` against every recorded
ending, including the quotation record against `sources/`. Five live tests start a private
PostgreSQL 16.2 cluster (a 50 ms `deadlock_timeout` keeps each case short) and exercise the
opposite-order deadlock, the ordered control, the retry pair, a lock timeout and a cancellation.

The probes start their own cluster under `pgdata/` and need PostgreSQL 16.2 server binaries. Put
their `bin` directory in `$PG_BIN`, or have `pg_ctl` on `PATH`, or install the `pgserver==0.1.4`
wheel in `requirements.txt`. Each probe sets `fsync`, `synchronous_commit`, `full_page_writes`
and `autovacuum` off and keeps `shared_buffers` at 16 MB. The cluster's Unix socket is placed in
the system temp directory, so a deep checkout path does not hit PostgreSQL's 107-byte socket
path limit; connections use TCP on loopback.

    python3 probes/02_deadlock.py        # 19 cells x 5 runs: the timer, victims, look-alikes, retry
    python3 probes/05_extra.py           # ring of four, 30 simultaneous runs, FK cycle, queues, 40001
    python3 probes/06_savepoint_locks.py # locks taken after a savepoint released, before it kept
    python3 probes/03_logs.py            # server log with log_lock_waits off and on
    python3 probes/01_host.py            # host, server package, lock defaults
    python3 probes/04_sources.py         # verify quotations against sources/ (or download them)

If `initdb` stops with `could not look up effective user ID`, the machine has no passwd entry
for your uid: build the shim with `cc -shared -fPIC probes/fakepw.c -o probes/fakepw.so` and
`pgprobe.py` puts it in `LD_PRELOAD` for the server processes only (or point `PGPROBE_PRELOAD`
at the `.so`). `results/01_host.json` to `results/06_savepoint_locks.json` are the probe
outputs; `results/08_tests.json` records the collected test count (74).

## What it cannot tell you

- One server version (16.2), one driver (asyncpg 0.32.0), loopback TCP, two to four sessions,
  three or four rows per table. Network latency, prepared transactions, DDL locks, index locks
  and rings of five or more transactions were not measured.
- Which transaction is aborted depends on whose `deadlock_timeout` check fires first; the manual
  says not to rely on it, and the 30-run simultaneous sample showed both sides winning.
- The "one check per wait" reading rests on `src/backend/storage/lmgr/proc.c` (the timer is
  armed once when a backend goes to sleep); the flip cell confirms it on this build, it is not
  a documented guarantee.
- `pg_locks` showed the wait as a `ShareLock` on the other session's transaction id, not as a
  granted row lock; a row lock taken by an uncommitted transaction is not visible there as a row.
- The queue is a 4-worker, 24-job, 40 ms-per-job loop; it is not a production driver.
- The savepoint lock probe, like the follow-up cells, is 5 runs each.

`sources/` holds the PostgreSQL 16 manual pages (and one PostgreSQL 19 logging page), the
PostgreSQL 16.2 `proc.c` and `errcodes.txt` the quotations were verified against.

The article's download has the same JSON with the probes, tests, sources and recorded text:
<https://techbobby.com/wp-content/uploads/2026/12/postgres-deadlock-records-1.zip>.

Article: <https://techbobby.com/postgresql-deadlock-detected-deadlock-timeout-picks-the-victim/>
