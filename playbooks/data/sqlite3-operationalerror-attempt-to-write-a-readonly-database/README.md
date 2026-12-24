# sqlite3.OperationalError: attempt to write a readonly database — the code, not the sentence

Python prints one sentence for seven extended SQLITE_READONLY codes, one directory code
and a moved-file code. This playbook measures which filesystem state produces which
code: 26 database states x 5 runs = 130 runs on Linux 6.12.123-guest-1.2 (x86_64) with
glibc 2.41, CPython 3.12.16 and SQLite 3.46.1, run as uid 1000 with every mode set by
`chmod`. Beside the matrix sit 7 WAL view cells x 5 runs (normal, `mode=ro`,
`immutable=1`), 5 timing cells x 3 sessions x 15 rounds (45 samples each: a read-only
file against a write lock held by a competing writer process), 3 preflight cost cells x
3 sessions x 15 rounds of 200 calls, and 34 quotations (18 documentation passages and 16
source lines) verified against the saved copies. `sandbox/sqlguard.py` turns the
extended code and a filesystem snapshot into one log line; `sandbox/quickfix.py` wraps
connect, execute and commit. 64 pytest checks hold the records (52 replay, 12 live).

## Short answer

- **Read `exc.sqlite_errorcode` before the sentence.** All four observed read-only codes
  print the same `attempt to write a readonly database`: `SQLITE_READONLY` (8, 11
  conditions), `SQLITE_READONLY_DIRECTORY` (1544, 3 conditions),
  `SQLITE_READONLY_DBMOVED` (1032, deleted under an open connection) and
  `SQLITE_READONLY_ROLLBACK` (776, 1 condition: a synced hot journal beside a 0444 file,
  where the `SELECT` itself fails). Three more family codes
  (`SQLITE_READONLY_RECOVERY` 264, `SQLITE_READONLY_CANTLOCK` 520,
  `SQLITE_READONLY_CANTINIT` 1288) were not reached; section 6.4 of the article names
  the source condition each needs.
- **Where the refusal arrives is the first triage fact.** connect 3, read 4, write 14,
  none 5. In 12 of the 26 states the read still succeeds, so a read-only health check
  passes while the write is refused.
- **A fix does not reach an open connection.** `fix_same_connection` opened on 0444,
  chmodded back to 0644 and still failed with 8; `fix_new_connection` reopened and
  committed.
- **`busy_timeout` does not delay a read-only refusal.** With `timeout=5` s the
  read-only write failed in 0.131 ms (p95 0.195 ms) while a competing writer process
  made the same write wait 5,009.726 ms (p95 5,011.502 ms). `SQLITE_BUSY` (5) and
  `SQLITE_BUSY_RECOVERY` (261) are worth waiting on; `SQLITE_BUSY_SNAPSHOT` (517)
  returns at once and needs `ROLLBACK` and a rerun.
- **WAL moves the failure one step earlier.** `dir_0555_wal` (0644 file, 0555 folder, WAL,
  no `-wal`/`-shm`) fails its first `SELECT` with `SQLITE_READONLY_DIRECTORY` (1544); with
  a writable `-wal`/`-shm` pair the same folder reads and writes. `immutable=1` on a live
  WAL database read 2 of 4 rows with no error, because it ignores the WAL.
- **Neighbours share the logging line.** `SQLITE_CANTOPEN` (14) came from 4 conditions
  (0000 file, `mode=ro` on a missing file, a directory path, a WAL copy with no `-shm`)
  and `SQLITE_NOTADB` (26) from one; `SQLITE_BUSY` (5) came only from the timing cells.
- **On a read-only mount the advice is a remount, not a chown.** `sqlguard.py` reads the
  mount flag with `statvfs` on the file and its directory and names the mount target with
  `findmnt`: `mount -o remount,rw "$(findmnt -n -o TARGET -T /srv/app/app.db)"`. That
  branch is unit-tested with a substituted `statvfs`; no read-only mount exists on this
  host. A WAL database with no `-wal`/`-shm` there fails the first read with
  `SQLITE_CANTOPEN` (14) instead of 8.

## What it measured

The 26 database states, five runs each (all 26 agreed in 5/5 runs):

| State | First failure | Code |
|---|---|---|
| `writable` | none | — |
| `file_0444` | write | 8 `SQLITE_READONLY` |
| `file_0400` | write | 8 `SQLITE_READONLY` |
| `file_0000` | connect | 14 `SQLITE_CANTOPEN` |
| `file_0444_wal` | write | 8 `SQLITE_READONLY` |
| `dir_0555_delete` | write | 1544 `SQLITE_READONLY_DIRECTORY` |
| `dir_0555_wal` | read | 1544 `SQLITE_READONLY_DIRECTORY` |
| `dir_0555_wal_shm` | none | — |
| `dir_0555_wal_shm_0444` | write | 8 `SQLITE_READONLY` |
| `file_0444_dir_0555` | write | 8 `SQLITE_READONLY` |
| `uri_mode_ro` | write | 8 `SQLITE_READONLY` |
| `pragma_query_only` | write | 8 `SQLITE_READONLY` |
| `symlink_0444` | write | 8 `SQLITE_READONLY` |
| `dbmoved_unlink` | write | 1032 `SQLITE_READONLY_DBMOVED` |
| `hot_journal_0444` | write | 8 `SQLITE_READONLY` |
| `hot_journal_synced_0444` | read | 776 `SQLITE_READONLY_ROLLBACK` |
| `chmod_after_connect` | none | — |
| `fix_same_connection` | write | 8 `SQLITE_READONLY` |
| `fix_new_connection` | none | — |
| `zero_byte_0444` | write | 8 `SQLITE_READONLY` |
| `uri_mode_ro_missing` | connect | 14 `SQLITE_CANTOPEN` |
| `path_is_dir` | connect | 14 `SQLITE_CANTOPEN` |
| `wal_copy_no_shm` | read | 14 `SQLITE_CANTOPEN` |
| `dev_null` | write | 1544 `SQLITE_READONLY_DIRECTORY` |
| `not_a_database` | read | 26 `SQLITE_NOTADB` |
| `wal_rename_away` | none | — |

The 7 WAL views of one database with 2 checkpointed rows and 2 rows still in the `-wal`
file (five runs each):

| View | Rows seen | Write | Code |
|---|---|---|---|
| `normal` | 4 | ok | — |
| `mode_ro` | 4 | fail | 8 `SQLITE_READONLY` |
| `immutable` | 2 | fail | 8 `SQLITE_READONLY` |
| `checkpointed_immutable` | 4 | — | — |

The timing cells (45 samples each; `timeout` in seconds):

| Cell | timeout s | Code | median ms | p95 ms |
|---|---:|---|---:|---:|
| `readonly_timeout5` | 5 | `SQLITE_READONLY` | 0.131 | 0.195 |
| `readonly_timeout0` | 0 | `SQLITE_READONLY` | 0.106 | 0.139 |
| `locked_timeout5` | 5 | `SQLITE_BUSY` | 5,009.726 | 5,011.502 |
| `locked_timeout0` | 0 | `SQLITE_BUSY` | 0.126 | 0.224 |
| `free_timeout0` | 0 | — | 19.505 | 29.400 |

The preflight cost cells (45 batched rounds of 200 calls each):

| Call | median µs | min to max µs |
|---|---:|---:|
| `inspect_path` | 35.9 | 33.9 to 37.8 |
| `preflight` | 37.4 | 36.9 to 39.5 |
| `connect` + `close` | 36.6 | 34.9 to 38.0 |

`hot_journal_0444` (writer killed before the commit sync) left a journal with first byte
0 and SQLite ignored it; `hot_journal_synced_0444` (killed after the sync wrote the
magic `d9d505f920a163d7`) made the first `SELECT` raise 776, and one writable open rolled
the journal back and returned 1,500 rows.

## Run it

    python3 -m pytest tests -q      # 64 checks: the module, every recorded cell, the
                                    # quotations, a live re-run of the boundaries
    python3 probes/01_host.py       # interpreter, SQLite library, locale
    python3 probes/02_matrix.py     # 26 database states x 5 runs
    python3 probes/03_codes.py      # result-code catalogue from the matrix
    python3 probes/04_steps.py      # where each state fails first
    python3 probes/06_immutable.py  # 7 WAL views (normal, mode=ro, immutable=1)
    python3 probes/07_timeout.py    # 5 timing cells: read-only vs a competing writer process
    python3 probes/08_preflight.py  # 3 cells: inspect_path, preflight, connect
    python3 probes/09_sources.py    # verify the 34 quotations (18 docs + 16 source lines)
    python3 probes/11_example.py    # sqlguard.py CLI and explain() output for the examples
    python3 probes/12_quickfix.py   # the Quick fix block, replayed on a temporary /srv/app tree

Requirements: Linux, Python 3.12, pytest. No third-party packages. The tests that need
to chmod files or build a hot journal run on the current uid; nothing needs root or a
network.

## Diagnose it

`sandbox/sqlguard.py` is standard library only:

    report = sqlguard.diagnose(path, exc, conn)     # dict: code, name, cause, fix, filesystem state
    print(sqlguard.explain(exc, path, conn))        # one log line
    python3 sandbox/sqlguard.py /path/to/app.db     # preflight; exit 1 when a write will fail

`READONLY_FAMILY` maps the seven extended codes that share the sentence to a cause;
`OTHER_CODES` and `BUSY_FAMILY` name the neighbouring codes (including
`SQLITE_BUSY_SNAPSHOT` 517, no wait, and `SQLITE_BUSY_RECOVERY` 261, a brief wait and
retry); `FIXES` maps each code name to the first change. `inspect_path(path)` returns
file mode, directory mode, the owner uid and euid, the read-only mount flag of the file
and its directory (`statvfs`), `-wal`/`-shm` presence with their modes and writability,
and the header's journal byte (2 = WAL). `classify(exc)` compares the primary code
(`code & 0xFF`); `cause(exc, info, query_only_on)` turns the snapshot into one sentence,
naming the owner when `st_uid` is not your uid and asking for a remount of the `findmnt`
target on a read-only mount; `fix_for(name, info)` returns the remount step only on a
read-only mount (chown would fail there too) and otherwise adds the owner prefix only
when this process cannot write. `preflight(path)` checks before a write whether the
file, the directory, the read-only mount or the WAL sidecars will refuse it.

    $ python3 sandbox/sqlguard.py /tmp/tb-app/app.db
    path: /tmp/tb-app/app.db
    header: delete  file mode: 444  dir: /tmp/tb-app (755)
    check database: FAIL - file mode 444, uid 1000
    check directory: ok - /tmp/tb-app (mode 755, uid 1000) is writable
    writable: no (database)
    (exit 1; the same file at 0644 prints writable: yes and exits 0)

`sandbox/quickfix.py` wraps `connect()`, the statement and `commit()` in one try, logs
the `explain()` line on any `sqlite3.Error` (CANTOPEN 14, NOTADB 26, BUSY 5 included),
rolls back and re-raises.

## What it cannot tell you

- **One host, one uid.** Linux 6.12.123-guest-1.2 (x86_64), glibc 2.41, CPython 3.12.16,
  SQLite 3.46.1, uid 1000, umask 022. No root, no read-only mount, no NFS or overlay
  filesystem, no Windows or macOS, no other Python version. The read-only-mount and
  second-uid branches are unit-tested with a substituted `statvfs` / `geteuid` only.
- **Not every family code was reached.** 264, 520 and 1288 have no recording here; the
  article quotes the SQLite source lines that show their preconditions instead.
- **The timing figures belong to this host.** Each is a median of 45 samples from three
  sessions (15 each), reported with nearest-rank p95 and min-max in
  `results/07_timeout.json` and `results/08_preflight.json`.
- **A documentation or source quotation is not a measurement.** Every number comes from
  the recorded JSON under `results/`; `sources/` holds the saved pages and source lines
  with sha256 in `sources/downloads.json`.
- **`results/10_preexisting.json`** is the overlap check against the published posts
  (no core hit, no slug or title collision); its probe is not part of this folder because
  it reads the site's WordPress credential from the environment.

Article: <https://techbobby.com/sqlite3-operationalerror-attempt-to-write-a-readonly-database/>
