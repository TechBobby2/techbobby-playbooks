# PostgreSQL 53300: who gets the last connection slot, and who waits

Eight probes against a private PostgreSQL 16.2 cluster on loopback: the three FATAL texts behind
53300, the queue in front of a full pool, and which timeout leaves the connection usable.

## Short answer

- **`53300` `sorry, too many clients already`** — the hard wall. Every slot the server has is in use,
  the superuser's reserve included. Nothing about roles or permissions helps here: the next attempt
  meets the same text until a backend goes away.
- **`53300` `remaining connection slots are reserved for roles with the SUPERUSER attribute`** — a
  reserved-slot wall, not `max_connections`. With `superuser_reserved_connections=3` on a 24-slot
  cluster, the application role `app` got 21 slots and the superuser 3, and `app` was refused while
  three slots sat free. A bigger pool fails at the same count.
- **`53300` with `reserved_connections` set** — the reserve is a slot budget of its own. With
  `reserved_connections=2` the application role stops at 19 and a member of
  `pg_use_reserved_connections` takes those 2; with `reserved_connections=0` the member gets 0 and is
  refused with the role text, because its missing privilege, not a count of free slots, is the answer.
- **`TimeoutError` with an empty message** — three endings share the class and the message, and only
  the stage of the call separates them: at `acquire` the pool queue ended the wait and no backend
  was touched, at `query` the server had the statement and cancelled it, at `connect` no session
  existed at all. The first is a requeue with a healthy pool; the second is a reusable connection with
  an unknown outcome.
- **`57014` and `55P03`** — `statement_timeout` and `lock_timeout` end the statement with a SQLSTATE
  and leave the connection usable outside a transaction. Inside a transaction block both abort it,
  and every later statement meets `25P02` until a `ROLLBACK`; the client-side command timeout is the
  different case, where the same backend answers `SELECT 1` immediately afterwards.
- **`57P01` and `InterfaceError: connection is closed`** — `pg_terminate_backend` reaches psql as the
  FATAL 57P01 it prints, and an idle asyncpg caller only as `InterfaceError` with no SQLSTATE, so the
  server's reason never arrives in the exception.

What to do about it: size the pool to the slots the role can actually get, not to `max_connections`;
keep the stage (`connect`, `acquire`, `query`) in the log line next to the exception class; and roll
back before reusing a connection after any server-side timeout.

## What it measured

A 24-slot cluster filled by role, `superuser_reserved_connections=3`:

| Role | Slots got | Next attempt returns | SQLSTATE |
|---|---|---|---|
| application role `app` | 21 | `remaining connection slots are reserved for roles with the SUPERUSER attribute` | 53300 |
| member of `pg_use_reserved_connections`, `reserved_connections=0` | 0 | same text as above | 53300 |
| superuser `postgres` | 3 | `sorry, too many clients already` | 53300 |

With `reserved_connections=2` the application role stops at 19, the member takes 2 more, and the
superuser still takes its 3. The member's refusal names the missing privilege, not a count.

24 tasks behind a pool, each task one `SELECT pg_sleep(20 ms)`:

| Pool size | Tasks served | Queue wait ms, median (min–max) | Makespan ms, median (min–max) |
|---|---|---|---|
| 2 | 24 of 24 | 114.9 (0.02–229.66) | 248.8 (247.8–251.1) |
| 4 | 24 of 24 | 53.7 (0.02–114.45) | 126.8 (126.0–136.6) |
| 8 | 24 of 24 | 25.0 (0.02–46.68) | 69.3 (68.8–71.0) |
| 12 | 24 of 24 | 15.9 (0.02–28.11) | 52.0 (50.8–53.5) |
| 16 | 14 of 24 (10 refused, 53300) | 8.5 (0.01–14.49) | 36.3 (35.0–39.7) |

The wait is roughly inversely proportional to the pool size: size × median wait is 229.7, 214.9,
200.3 and 190.3 ms at sizes 2, 4, 8 and 12. The last row is past the 14 slots an application role
is allowed on this cluster, so the accounting changes from waiting to refusing.

The two `TimeoutError` endings, same class and same empty message:

| Ending | Measured | Same connection after |
|---|---|---|
| `pool.acquire(timeout=250 ms)` behind a 2-connection pool, 150 ms queries | 4 served, 4 timed out at 251.1 ms; 4 rows reached; makespan 305.5 ms (304.7–587.1) | the pool is healthy; the timed-out task never reached a backend |
| `command_timeout=250 ms` against a 1,000 ms query | `TimeoutError` at 251.42 ms | the same backend pid answers `SELECT 1` |

Server-side endings, five runs each: `statement_timeout=200 ms` ends a `pg_sleep(2 s)` in
`QueryCanceledError` 57014 at 200.48 ms and the connection stays usable; inside a transaction
every later statement meets `InFailedSQLTransactionError` 25P02 until `ROLLBACK`. `lock_timeout`
ends in `LockNotAvailableError` 55P03 at 200.89 ms (200.78–200.96), and inside a transaction at
200.89 ms (200.84–200.95) the connection is aborted the same way. `pg_terminate_backend` reaches a
psql client as the FATAL 57P01 it prints, and an asyncpg caller that was idle only as
`InterfaceError: connection is closed`, with no SQLSTATE.

An 8-slot cluster (7 slots for the role) with `idle_session_timeout=1,000 ms` returned the first
slot at 986.5 ms and all 7 at 1,007.4 ms; the next pooled query then took 1.61 ms on a new
backend. `idle_in_transaction_session_timeout=500 ms` removed the backend at 507.3 ms.

## Classify your own error

`poolverdict.classify()` reads one observation and returns five facts, not one: the kind, whether the
call reached a server, whether the same connection is usable afterwards, whether the outcome is
settled, and what a retry would meet. A field the caller did not keep stays `None` in the module as
well, so a missing stage or SQLSTATE becomes an honest `unknown` rather than a guess. One line per
case, run against this build:

    $ python3 -c "import sys; sys.path.insert(0, 'sandbox'); import poolverdict
    for obs in ({'stage': 'acquire', 'class': 'TimeoutError'},
                {'stage': 'query', 'class': 'TimeoutError'},
                {'class': 'TimeoutError'},
                {'stage': 'connect', 'class': 'PostgresError', 'sqlstate': '53300', 'message': 'sorry, too many clients already'},
                {'stage': 'query', 'class': 'PostgresError', 'sqlstate': '57014', 'in_transaction': True}):
        print(poolverdict.classify(obs))"

    Verdict(kind='pool_queue_timeout', reached_server=False, connection_usable=False, outcome_known=True, retry='requeue', reason='the pool queue ended the wait')
    Verdict(kind='command_timeout', reached_server=True, connection_usable=True, outcome_known=False, retry='reuse', reason='the client cancelled a query the server had received')
    Verdict(kind='unknown_timeout', reached_server=False, connection_usable=False, outcome_known=False, retry='inspect_or_rollback', reason='a TimeoutError with no stage: a queue wait, a connect and a command timeout all read this way')
    Verdict(kind='refused_53300', reached_server=True, connection_usable=False, outcome_known=True, retry='backoff', reason='SQLSTATE 53300 at connect')
    Verdict(kind='statement_timeout', reached_server=True, connection_usable=False, outcome_known=True, retry='rollback_first', reason='SQLSTATE 57014 inside a transaction')

The first three are the same exception and the same empty message, read three ways by the stage alone:
nothing reached a server and the pool is fine, the server had the statement and the connection
survives with an unknown outcome, or nobody reported enough to say. The last two show the same
`57014` taking `rollback_first` inside a transaction and `reuse` outside one, which is why the module
asks for the transaction state instead of assuming it.

## Run it

    python3 -m pytest tests -q

    50 passed in 0.12s

The tests read the recorded JSON under `results/` and assert the verdict module against every
recorded ending; they need no database and no network. `tests/test_sources.py` also checks each
quoted PostgreSQL line against the file under `sources/` and its line number. The tests replay the
records; running a probe is what measures a cluster again.

The probes start their own cluster and need server binaries. Put PostgreSQL 16.2's `bin`
directory in `$PG_BIN`, or have `pg_ctl` on `PATH`, or install the `pgserver` wheel, then:

    python3 -m pip install -r requirements.txt
    python3 probes/02_wall.py       # reserved_connections 0 and 2, five fill cycles each
    python3 probes/03_poolcurve.py  # 24 tasks at pool sizes 2-16, and four pools of four
    python3 probes/04_queue.py      # acquire timeout against command timeout
    python3 probes/05_timeouts.py   # statement_timeout, lock_timeout, 57P01, pg_terminate_backend
    python3 probes/06_idle.py       # idle_session_timeout and idle_in_transaction_session_timeout
    python3 probes/07_slotcost.py   # connect time and per-backend memory, 32 connections

## What it cannot tell you

- One server version (16.2), one driver (asyncpg 0.32.0), loopback TCP with trust authentication,
  and one fixed query (`SELECT pg_sleep`). PgBouncer, psycopg, SQLAlchemy, TLS, replication
  connections and real query cost were not measured.
- Five runs per cell on one host (4 CPUs, 16 MB `shared_buffers`, `fsync`,
  `synchronous_commit`, `full_page_writes` and `autovacuum` off). The timings are this host's.
- One recorded run of the acquire-timeout case served 2 tasks and made 587.1 ms, well above the
  other four; its refusals all ended by 251.3 ms, so a served task's return was the last one, but
  the record keeps no per-task timestamp to say whether the extra time sat in the statement or in
  the reset a release runs. It is reported as an unexplained outlier, not folded into the median.
- The memory figures include the `shared_buffers` mapping every backend touches, which is why
  VmRSS, Pss and Private_Dirty are reported side by side.
- It cannot tell you which statement was running on a backend you terminated, or why a role was
  refused beyond the text it got: the SQLSTATE is the same 53300 for all three walls.

`results/01_host.json` to `results/08_sources.json` are the probe outputs the tests read, and
`sources/` holds the quoted PostgreSQL 16.2 files. The article's download has the same JSON with
the probes and tests: <https://techbobby.com/wp-content/uploads/2026/12/postgres-53300-records-1.zip>.

Article: <https://techbobby.com/postgresql-53300-too-many-clients-last-slot-and-the-queue/>
