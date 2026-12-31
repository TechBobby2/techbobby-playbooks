# sqlite3.IntegrityError: UNIQUE constraint failed — which clause to use

Sixteen constraint definitions, each attempted five times in a fresh child interpreter on
CPython 3.12.16 with SQLite 3.46.1 (80 runs): 12 raised `sqlite3.IntegrityError` under six
error names, 8 of them beginning with the words `UNIQUE constraint failed` (three of those
are primary keys, code 1555, against UNIQUE's 2067), and 4 rows went in without an error.
Eight conflict clauses show what each does to the row and the transaction: `OR ROLLBACK`
ends it, `OR REPLACE` moves the id from 1 to 2 and fires no delete trigger (with
`foreign_keys = ON` its delete still cascades to child rows), `ON CONFLICT DO UPDATE`
keeps the id, and `INSERT OR IGNORE` swallows UNIQUE, NOT NULL and CHECK failures but
still raises on a foreign key (787). In a four-thread race check-then-insert raised 0 to 5
uncaught errors per run while one atomic statement raised none, and over 100,000 rows in
one transaction with `PRAGMA synchronous = OFF`, `INSERT OR IGNORE` took 95.797 ms, the
UPSERT 99.791 ms and `SELECT`-then-`INSERT` 176.580 ms. Changing line 14 to
`ON CONFLICT(email) DO UPDATE` takes the profile-sync Quick fix from exit 1 to exit 0 in
5 of 5 runs. `sandbox/sqliteconflict.py` builds the clause and reads the error code,
`sandbox/recipes.py` holds the signup, import, composite-key and partial-index recipes,
and 67 pytest checks hold the records.

Article: <https://techbobby.com/sqlite3-integrityerror-unique-constraint-failed-conflict-clauses/>

## Run it

    python3 -m pip install -r requirements.txt
    python3 -m pytest tests -q

    67 passed

CPython 3.12 with pytest 8.3.4, standard library only; nothing needs the network. The 67
checks are 20 replay checks (`tests/test_records.py`) that compare the recorded JSON under
`results/` with the figures the article prints, and 47 module checks
(`tests/test_sqliteconflict.py`) that exercise `sandbox/sqliteconflict.py` and
`sandbox/recipes.py` against in-memory databases. `sandbox/sqliteconflict.py` is also run
by `probes/08_module.py` as 34 function checks, five times each in a fresh interpreter;
those 34 module-probe checks and the 67 pytest checks are different sets. The probes under
`probes/` are the harness that produced the records and are not run in CI.
`probes/10_preexisting.py` is not shipped here because it calls the blog's REST API with a
credential; its record `results/10_preexisting.json` is shipped because a test reads it.

## Expected output

    $ python3 sandbox/snippet_before.py
    sqlite3.IntegrityError: UNIQUE constraint failed: users.email
    $ echo $?
    1

    $ python3 sandbox/snippet_after.py
    users: 1 rows, ada@example.com -> Ada L.
    $ echo $?
    0

The Quick fix is one line: the INSERT at line 14 of the 26-line script becomes
`INSERT INTO users (email, name) VALUES (?, ?) ON CONFLICT(email) DO UPDATE SET name =
excluded.name`. That is a profile sync, not a signup: `DO UPDATE` overwrites the stored
name, so a real signup uses `ON CONFLICT(email) DO NOTHING` and answers `409 Conflict`
when `rowcount` is 0 (`recipes.register`). With no duplicate, `sandbox/snippet_before_clean.py`
exits 0 and prints `users: 2 rows, ada@example.com -> Ada`: the error depends on the data,
not on the line. `sandbox/snippet_or_ignore.py` exits 0 and keeps the first name
(`users: 1 rows, ada@example.com -> Ada`), and `sandbox/snippet_catch_update.py` catches
`IntegrityError` then updates; it prints the After output, `users: 1 rows, ada@example.com
-> Ada L.`.

## What it measured

| Probe | What ran | Result |
|---|---|---|
| Experiment A (`results/02_constraints.json`) | 16 constraint definitions x 5 fresh interpreters = 80 | 12 IntegrityError under 6 error names, 4 rows admitted; 16 of 16 cells identical in 5 of 5 runs; 8 of 12 raising cases start with `UNIQUE constraint failed` (3 primary keys 1555, 5 UNIQUE 2067); other names: NOTNULL 1299, CHECK 275, FOREIGNKEY 787, TRIGGER 1811 |
| Experiment B (`results/03_clauses.json`) | 8 conflict clauses x 5 fresh interpreters = 40 | 4 raised, 4 returned normally; OR ROLLBACK leaves `in_transaction` False, ABORT and FAIL keep it True; OR REPLACE id 1 to 2 with an INSERT audit row only; ON CONFLICT DO UPDATE keeps id 1 with an UPDATE row; multi-row kept default ABORT 1, FAIL 2, IGNORE 3 of 3 |
| Race (`results/04_race.json`) | 4 threads x 200 shared keys x 4 write shapes x 5 runs = 20, 800 attempts per run | check-then-insert 2 uncaught per run as median (range 0 to 5; runs 1,3,5,0,2); the other three shapes 0; 200 rows in every cell; 0 `database is locked` |
| Cost (`results/05_cost.json`) | 5 shapes x 3 sizes (1,000 / 10,000 / 100,000) x 5 timed repeats after one warm-up, 1 in 10 rows already present, `synchronous = OFF` | 100,000 rows: INSERT OR IGNORE 95.797 ms, OR REPLACE 96.891 ms, UPSERT 99.791 ms, catch IntegrityError 103.462 ms, SELECT-then-INSERT 176.580 ms; same median order at all 3 sizes |
| synchronous FULL (`results/11_sync_full.json`) | 5 shapes x 5 repeats at 10,000 rows, default `synchronous = FULL`, one transaction | 8.999 ms (OR IGNORE) to 17.127 ms (SELECT-then-INSERT), same median order; on tmpfs an fsync is nearly free, not a durability measurement |
| Quick fix (`results/06_quickfix.json`) | 5 layouts x 5 fresh interpreters = 25 | before exit 1 (`sqlite3.IntegrityError: UNIQUE constraint failed: users.email`, 5 of 5 identical); after exit 0 prints `users: 1 rows, ada@example.com -> Ada L.` (5 of 5); new-email control exits 0 |
| Module (`results/08_module.json`) | sqliteconflict.py 34 function checks x 5 fresh interpreters, plus a four-thread upsert stress run x 5 (0.4 s each) | 34 of 34 as expected every run, 34 byte-identical; stress 5,748 to 6,126 writes per run, 0 errors, 50 rows |
| Edge cases (`results/09_edges.json`) | 18 cases x 5 fresh interpreters = 90 | 18 of 18 identical: partial-target refusal, OR IGNORE swallowing NOT NULL while DO NOTHING keeps it, savepoint rollback on autocommit and inside a caller's transaction, NULL composite key, partial-index exit, falsy values, SQLITE_CONSTRAINT_ROWID 2579 |
| REPLACE and foreign keys (`results/12_replace_fk.json`) | 10 cases x 5 fresh interpreters = 50 | 10 of 10 identical: with `foreign_keys = ON` the REPLACE delete cascades (children 0) and SET NULL fires even with recursive_triggers off; RESTRICT and NO ACTION raise `FOREIGN KEY constraint failed`; with foreign_keys off the child is orphaned; the UPSERT keeps parent and child |
| OR IGNORE (`results/13_or_ignore.json`) | 6 cases x 5 fresh interpreters = 30 | UNIQUE, NOT NULL and CHECK swallowed (`rowcount 0`); FOREIGN KEY raised `SQLITE_CONSTRAINT_FOREIGNKEY` 787 in both the single-row and two-row cases (`rows=0`); `register()` first=True second=False |
| Schema quirks (`results/14_schema_quirks.json`) | 6 cases x 5 fresh interpreters = 30 | an INTEGER PRIMARY KEY given NULL stored rowids 1 and 2 (`ids=1,2 rows=2`); a TEXT PRIMARY KEY stored two NULLs; `NOT NULL` or `WITHOUT ROWID` refused with 1299; precheck `groups=2 NULL:2 a@x:2`; CREATE UNIQUE INDEX refused with 2067 |
| Sources (`results/07_sources.json`) | 15 documentation passages, 4 CPython 3.12.16 source line ranges | 19 of 19 verified verbatim against `sources/` |

## Read an error you already have

`sandbox/sqliteconflict.py` is one standard-library module.

- `quote_ident(name)` double-quotes an SQL identifier and refuses an empty or non-string
  name. `row_count(con, table)` counts the rows of a quoted table name.
- `unique_indexes(con, table)` lists every UNIQUE index on a table with its columns,
  origin and partial flag; an INTEGER PRIMARY KEY has no index row and is not listed.
  `conflict_target_for(con, table, columns)` returns the index name whose columns match
  exactly the given list, or None (a partial or expression index never matches).
- `upsert(con, table, key_columns, values)` builds `INSERT ... ON CONFLICT(key) DO UPDATE
  SET col = excluded.col` from a mapping; when every column is a key, DO NOTHING is used.
  `upsert_do_nothing(con, table, key_columns, values)` returns True when a row was
  inserted. `upsert_many(con, table, key_columns, rows)` runs executemany between
  `SAVEPOINT` and `RELEASE` and returns the number of rows changed; a constraint error
  rolls back only this batch, on an autocommit connection (`isolation_level=None`) as well
  as inside a caller's open transaction, which stays open and is not committed.
- `insert_or_ignore(con, table, values)` runs `INSERT OR IGNORE` and returns True when
  `rowcount` is 1. It ignores UNIQUE, NOT NULL and CHECK violations; a FOREIGN KEY
  violation still raises `IntegrityError` (SQLITE_CONSTRAINT_FOREIGNKEY, 787).
- `classify(exc)` reads `sqlite_errorname` and returns `unique` / `primarykey` / `notnull`
  / `check` / `foreignkey` / `trigger` / `other`; SQLITE_CONSTRAINT_ROWID is mapped to
  `unique`. `is_unique_violation(exc)` is True for unique (ROWID included) and primarykey
  only. `error_detail(exc)` returns type, message, code, name and kind.
- `sandbox/recipes.py` runs against three tables (a `users` table with a UNIQUE email, a
  `WITHOUT ROWID` memberships table with a composite key, an invites table with a partial
  unique index): `register()` refuses a duplicate with DO NOTHING and returns False (answer
  409 Conflict), `signup()` is the profile-sync Quick fix as a function, `import_users()`
  uses OR IGNORE and returns (inserted, skipped), `add_member()` names both composite key
  columns, `invite()` repeats the partial index's `WHERE` clause in the conflict target
  and `invite_ignore()` avoids the target with OR IGNORE.

## What it cannot tell you

- One Linux host (kernel 6.12.123-guest-1.2, x86_64, 4 CPUs, glibc 2.41), one CPython
  (3.12.16), one SQLite (3.46.1, module 2.6.0), default rollback journal, a fresh tmpfs
  directory per run, no reader load, no WAL, no busy_timeout sweep. No Python 3.13
  interpreter is installed on the host that recorded the numbers, so 3.13 and the
  free-threaded build were not run; Windows, macOS, PyPy and a network filesystem were
  not run.
- Five runs per cell are five runs, not a guarantee: the check-then-insert race produced 0
  uncaught errors in one of its five runs and 5 in another.
- The cost timing runs inside one transaction per run with `PRAGMA synchronous = OFF`, so
  it measures statement and constraint work, not commit durability; the `synchronous =
  FULL` run was on tmpfs, where an fsync is nearly free, so it only shows that the setting
  does not reorder the shapes inside one transaction.
- `sqlite_errorcode` and `sqlite_errorname` exist from Python 3.11; earlier interpreters
  have neither, and `classify()` then falls back to the message text. The messages are the
  exact strings SQLite 3.46.1 returns; other versions may word them differently.

The repository's own code is MIT (see the repository `LICENSE`). The documentation pages and
the source line extracts under `sources/` are third-party material kept for quotation checks,
outside the MIT license; see the repository `THIRD_PARTY.md`.
