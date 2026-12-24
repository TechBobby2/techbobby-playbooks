"""Twenty-six database states, each run five times: where SQLite refuses and with which code.

    python3 probes/02_matrix.py     # writes results/02_matrix.json
"""
from __future__ import annotations

import os
import pathlib
import shutil
import signal
import sqlite3
import subprocess
import sys
import textwrap
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SCRATCH = ROOT / "scratch" / "matrix"
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from common import capture, repeat, save  # noqa: E402

ROWS = 3
RUNS = 5
JOURNAL_MAGIC = bytes.fromhex("d9d505f920a163d7")
HOT_ROWS = 1500
HOT_PAD = 700


def make_db(path: pathlib.Path, rows: int = ROWS, wal: bool = False) -> None:
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"r{i}",) for i in range(rows)])
    con.commit()
    con.close()


def open_con(path, uri: bool = False, timeout: float = 5.0):
    return sqlite3.connect(f"file:{path}?{uri}" if isinstance(uri, str) else str(path),
                           uri=bool(uri), timeout=timeout)


def try_connect(path, uri: bool = False):
    """Open a connection and return (outcome_record, connection_or_None)."""
    try:
        return {"ok": True}, open_con(path, uri=uri)
    except sqlite3.Error as exc:
        return {"ok": False, "error_type": type(exc).__name__, "error_message": str(exc),
                "sqlite_errorcode": getattr(exc, "sqlite_errorcode", None),
                "sqlite_errorname": getattr(exc, "sqlite_errorname", None)}, None


def step_read(con) -> dict:
    return capture(lambda: con.execute("SELECT count(*) FROM t").fetchone()[0])


def step_write(con, sql: str = "INSERT INTO t(v) VALUES('new')") -> dict:
    def run():
        con.execute(sql)
        con.commit()
        return con.total_changes
    return capture(run)


def sample(key: str, label: str, kind: str, body) -> dict:
    """Run one condition in a fresh directory and keep the three step records."""
    folder = SCRATCH / key
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    record = None
    try:
        record = body(folder)
    finally:
        for root, dirs, files in os.walk(folder):
            os.chmod(root, 0o755)
            for name in dirs:
                os.chmod(os.path.join(root, name), 0o755)
            for name in files:
                os.chmod(os.path.join(root, name), 0o644)
        shutil.rmtree(folder, ignore_errors=True)
    record.update({"key": key, "label": label, "kind": kind})
    return record


def base(d: pathlib.Path, wal: bool = False) -> pathlib.Path:
    path = d / "app.db"
    make_db(path, wal=wal)
    return path


# ------------------------------------------------------------------ the conditions
def c_writable(d):
    path = base(d)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_file_mode(mode: int):
    def body(d):
        path = base(d)
        os.chmod(path, mode)
        outcome, con = try_connect(path)
        if con is None:
            return {"connect": outcome}
        try:
            return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
        finally:
            con.close()
    return body


def c_0444_wal(d):
    path = base(d, wal=True)
    os.chmod(path, 0o444)
    try:
        con = open_con(path)
    except sqlite3.Error as exc:
        return {"connect": {"ok": False, "error_type": type(exc).__name__,
                            "error_message": str(exc),
                            "sqlite_errorcode": getattr(exc, "sqlite_errorcode", None),
                            "sqlite_errorname": getattr(exc, "sqlite_errorname", None)}}
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_dir_0555(d):
    path = base(d)
    os.chmod(d, 0o555)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_dir_0555_wal(d):
    path = base(d, wal=True)
    os.chmod(d, 0o555)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def wal_with_files(d, files_mode: int):
    """WAL database with a live -wal and -shm held open by a first connection."""
    path = base(d, wal=True)
    holder = sqlite3.connect(path)
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("INSERT INTO t(v) VALUES('w')")
    holder.commit()
    for suffix in ("", "-wal", "-shm"):
        os.chmod(str(path) + suffix, files_mode)
    os.chmod(d, 0o555)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()
        holder.close()


def c_dir_0555_wal_shm(d):
    return wal_with_files(d, 0o644)


def c_dir_0555_wal_shm_0444(d):
    return wal_with_files(d, 0o444)


def c_0444_dir_0555(d):
    path = base(d)
    os.chmod(path, 0o444)
    os.chmod(d, 0o555)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_uri_mode_ro(d):
    path = base(d)
    con = open_con(path, uri="mode=ro")
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_pragma_query_only(d):
    path = base(d)
    con = open_con(path)
    try:
        con.execute("PRAGMA query_only=ON")
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_symlink_0444(d):
    target = base(d)
    link = d / "link.db"
    os.symlink(target, link)
    os.chmod(target, 0o444)
    con = open_con(link)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_dbmoved_unlink(d):
    path = base(d)
    con = open_con(path)
    try:
        read = step_read(con)
        os.unlink(path)
        return {"connect": {"ok": True}, "read": read, "write": step_write(con)}
    finally:
        con.close()


def c_hot_journal(d):
    """Kill the writer inside an open transaction: the journal header is still zeroed."""
    path = d / "app.db"
    make_db(path, rows=5)
    code = textwrap.dedent(f"""
        import os, sqlite3
        con = sqlite3.connect({str(path)!r})
        con.execute("BEGIN IMMEDIATE")
        con.execute("INSERT INTO t(v) VALUES('hot')")
        os.kill(os.getpid(), 9)
    """)
    subprocess.run([sys.executable, "-c", code])
    journal = d / "app.db-journal"
    head = journal.read_bytes()[:16] if journal.exists() else b""
    os.chmod(path, 0o444)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con),
                "journal_bytes": journal.stat().st_size if journal.exists() else 0,
                "journal_first_byte": head[0] if head else None}
    finally:
        con.close()


def c_hot_journal_synced(d):
    """Kill the writer once the commit sync has written the journal magic: a true hot journal.

    The table is padded to about a megabyte so the window between the header sync and the
    removal of the journal is wide enough to poll the journal's first eight bytes.
    """
    path = d / "app.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)",
                    [(f"r{i}" + "x" * HOT_PAD,) for i in range(HOT_ROWS)])
    con.commit()
    con.close()
    code = textwrap.dedent(f"""
        import sqlite3
        con = sqlite3.connect({str(path)!r}, isolation_level=None)
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE t SET v = randomblob({HOT_PAD})")
        con.execute("COMMIT")
    """)
    writer = subprocess.Popen([sys.executable, "-c", code])
    journal = pathlib.Path(str(path) + "-journal")
    killed = False
    deadline = time.monotonic() + 20.0
    while writer.poll() is None and time.monotonic() < deadline:
        try:
            with open(journal, "rb") as handle:
                head8 = os.pread(handle.fileno(), 8, 0)
            if head8 == JOURNAL_MAGIC:
                os.kill(writer.pid, signal.SIGKILL)
                killed = True
                break
        except FileNotFoundError:
            pass
    writer.wait(timeout=10)
    if not killed or not journal.exists():
        raise RuntimeError("the writer finished before the journal magic was seen")
    head = journal.read_bytes()[:16]
    os.chmod(path, 0o444)
    con = open_con(path)
    try:
        record = {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con),
                  "journal_bytes": journal.stat().st_size,
                  "journal_first_byte": head[0], "journal_magic": head[:8].hex(),
                  "killed_after_sync": killed}
    finally:
        con.close()
    # One writable open rolls the hot journal back; the row count proves the recovery.
    os.chmod(path, 0o644)
    rec = open_con(path)
    try:
        record["recovered"] = step_read(rec)
    finally:
        rec.close()
    return record


def c_chmod_after_connect(d):
    path = base(d)
    con = open_con(path)
    try:
        read = step_read(con)
        os.chmod(path, 0o444)
        return {"connect": {"ok": True}, "read": read, "write": step_write(con)}
    finally:
        con.close()


def c_fix_same_connection(d):
    path = base(d)
    os.chmod(path, 0o444)
    con = open_con(path)
    try:
        read = step_read(con)
        os.chmod(path, 0o644)
        return {"connect": {"ok": True}, "read": read, "write": step_write(con)}
    finally:
        con.close()


def c_fix_new_connection(d):
    path = base(d)
    os.chmod(path, 0o444)
    first = open_con(path)
    read = step_read(first)
    os.chmod(path, 0o644)
    first.close()
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": read, "write": step_write(con)}
    finally:
        con.close()


def c_zero_byte_0444(d):
    path = d / "empty.db"
    path.write_bytes(b"")
    os.chmod(path, 0o444)
    con = open_con(path)
    try:
        return {"connect": {"ok": True}, "read": None,
                "write": step_write(con, "CREATE TABLE t(v)")}
    finally:
        con.close()


def c_uri_mode_ro_missing(d):
    outcome, con = try_connect(d / "missing.db", uri="mode=ro")
    if con is not None:
        con.close()
    return {"connect": outcome}


def c_path_is_dir(d):
    outcome, con = try_connect(d)
    if con is not None:
        con.close()
    return {"connect": outcome}


def c_wal_copy_no_shm(d):
    src = d / "src"
    src.mkdir()
    path = src / "app.db"
    make_db(path, wal=True)
    holder = sqlite3.connect(path)
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("INSERT INTO t(v) VALUES('w')")
    holder.commit()
    copy = d / "copy"
    copy.mkdir()
    shutil.copy(path, copy / "app.db")
    shutil.copy(str(path) + "-wal", copy / "app.db-wal")
    holder.close()
    os.chmod(copy, 0o555)
    outcome, con = try_connect(copy / "app.db")
    if con is None:
        return {"connect": outcome}
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_dev_null(d):
    con = open_con("/dev/null")
    try:
        return {"connect": {"ok": True}, "read": None,
                "write": step_write(con, "CREATE TABLE t(v)")}
    finally:
        con.close()


def c_not_a_database(d):
    path = d / "notes.txt"
    path.write_text("hello world\n" * 50, encoding="utf-8")
    outcome, con = try_connect(path)
    if con is None:
        return {"connect": outcome}
    try:
        return {"connect": {"ok": True}, "read": step_read(con), "write": step_write(con)}
    finally:
        con.close()


def c_wal_rename_away(d):
    path = base(d, wal=True)
    con = open_con(path)
    try:
        read = step_read(con)
        os.rename(path, d / "moved.db")
        return {"connect": {"ok": True}, "read": read, "write": step_write(con)}
    finally:
        con.close()


CONDITIONS = [
    ("writable", "0644 file, 0755 dir, DELETE journal", "permission", c_writable),
    ("file_0444", "0444 file, DELETE journal", "permission", c_file_mode(0o444)),
    ("file_0400", "0400 file, DELETE journal", "permission", c_file_mode(0o400)),
    ("file_0000", "0000 file, DELETE journal", "permission", c_file_mode(0o000)),
    ("file_0444_wal", "0444 file, WAL mode", "permission", c_0444_wal),
    ("dir_0555_delete", "0644 file, 0555 dir, DELETE journal", "directory", c_dir_0555),
    ("dir_0555_wal", "0644 file, 0555 dir, WAL, no -wal/-shm", "directory", c_dir_0555_wal),
    ("dir_0555_wal_shm", "0644 file, 0555 dir, WAL, -wal and -shm exist", "directory",
     c_dir_0555_wal_shm),
    ("dir_0555_wal_shm_0444", "0444 file, 0555 dir, WAL, -wal and -shm exist", "directory",
     c_dir_0555_wal_shm_0444),
    ("file_0444_dir_0555", "0444 file, 0555 dir, DELETE journal", "directory", c_0444_dir_0555),
    ("uri_mode_ro", "file:...?mode=ro on a 0644 file", "connection", c_uri_mode_ro),
    ("pragma_query_only", "PRAGMA query_only=ON on a 0644 file", "connection",
     c_pragma_query_only),
    ("symlink_0444", "symlink to a 0444 file", "permission", c_symlink_0444),
    ("dbmoved_unlink", "0644 file, unlinked after connect", "moved", c_dbmoved_unlink),
    ("hot_journal_0444", "0444 file, killed writer: journal first byte 0 (not hot)",
     "permission", c_hot_journal),
    ("hot_journal_synced_0444", "0444 file with a synced hot journal (magic set)",
     "permission", c_hot_journal_synced),
    ("chmod_after_connect", "0644 connect, chmod 0444 before the write", "fix", c_chmod_after_connect),
    ("fix_same_connection", "opened on 0444, chmod 0644, same connection", "fix",
     c_fix_same_connection),
    ("fix_new_connection", "opened on 0444, chmod 0644, new connection", "fix", c_fix_new_connection),
    ("zero_byte_0444", "empty 0444 file: CREATE TABLE", "boundary", c_zero_byte_0444),
    ("uri_mode_ro_missing", "file:missing.db?mode=ro", "boundary", c_uri_mode_ro_missing),
    ("path_is_dir", "connect() on a directory path", "boundary", c_path_is_dir),
    ("wal_copy_no_shm", "0644 WAL db + -wal, 0555 dir, no -shm", "boundary", c_wal_copy_no_shm),
    ("dev_null", "/dev/null: CREATE TABLE", "boundary", c_dev_null),
    ("not_a_database", "a text file connected as a database", "boundary", c_not_a_database),
    ("wal_rename_away", "0644 WAL db, renamed after connect", "moved", c_wal_rename_away),
]


def first_failure(record: dict) -> str:
    connect = record.get("connect") or {"ok": True}
    if not connect.get("ok"):
        return "connect"
    read = record.get("read")
    if read is not None and not read.get("ok"):
        return "read"
    write = record.get("write")
    if write is not None and not write.get("ok"):
        return "write"
    return "none"


def main() -> None:
    cells = {}
    for key, label, kind, body in CONDITIONS:
        record = repeat(lambda body=body, key=key, label=label, kind=kind:
                        sample(key, label, kind, body), RUNS)
        record["first_failure"] = first_failure(record)
        cells[key] = record
        write = record.get("write")
        if write is None:
            outcome = "not attempted"
        elif write.get("ok"):
            outcome = "ok"
        else:
            outcome = f"{write.get('sqlite_errorname')} {write.get('sqlite_errorcode')}"
        print(f"{key:24} first={record['first_failure']:8} write={outcome:32} "
              f"identical={record['identical_runs']}/{RUNS}")
    payload = {
        "meta": {"cells": len(CONDITIONS), "runs_each": RUNS, "runs_total": len(CONDITIONS) * RUNS,
                 "rows_seeded": ROWS},
        "cells": cells,
    }
    save("02_matrix.json", payload)
    print(f"{len(CONDITIONS)} conditions x {RUNS} runs = {len(CONDITIONS) * RUNS} runs")


if __name__ == "__main__":
    main()
