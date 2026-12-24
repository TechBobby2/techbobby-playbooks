"""A live re-run of the recorded boundaries: every code and row count is reproduced now."""
from __future__ import annotations

import os
import pathlib
import signal
import sqlite3
import subprocess
import sys
import time

import pytest

import sqlguard


def make_db(path, rows=3, wal=False):
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"r{i}",) for i in range(rows)])
    con.commit()
    con.close()
    return path


def write_error(path, uri=None):
    con = sqlite3.connect(f"file:{path}?{uri}" if uri else str(path), uri=bool(uri))
    try:
        con.execute("INSERT INTO t(v) VALUES('x')")
        con.commit()
    except sqlite3.OperationalError as exc:
        con.close()
        return exc
    con.close()
    raise AssertionError("the write succeeded")


def test_readonly_file_is_8_and_reads_still_work(tmp_path):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 3
    con.close()
    exc = write_error(path)
    assert (exc.sqlite_errorcode, exc.sqlite_errorname) == (8, "SQLITE_READONLY")


def test_readonly_directory_is_1544(tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    path = make_db(folder / "app.db")
    os.chmod(folder, 0o555)
    try:
        exc = write_error(path)
        assert exc.sqlite_errorcode == 1544
        assert exc.sqlite_errorname == "SQLITE_READONLY_DIRECTORY"
    finally:
        os.chmod(folder, 0o755)


def test_wal_directory_without_shm_fails_on_read(tmp_path):
    folder = tmp_path / "wal"
    folder.mkdir()
    path = make_db(folder / "app.db", wal=True)
    os.chmod(folder, 0o555)
    try:
        con = sqlite3.connect(path)
        with pytest.raises(sqlite3.OperationalError) as caught:
            con.execute("SELECT count(*) FROM t").fetchone()
        assert caught.value.sqlite_errorcode == 1544
        con.close()
    finally:
        os.chmod(folder, 0o755)


def test_unlinked_file_is_1032(tmp_path):
    path = make_db(tmp_path / "app.db")
    con = sqlite3.connect(path)
    con.execute("SELECT count(*) FROM t").fetchone()
    os.unlink(path)
    with pytest.raises(sqlite3.OperationalError) as caught:
        con.execute("INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 1032
    con.close()


def test_fix_needs_a_new_connection(tmp_path):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    old = sqlite3.connect(path)
    old.execute("SELECT count(*) FROM t").fetchone()
    os.chmod(path, 0o644)
    with pytest.raises(sqlite3.OperationalError) as caught:
        old.execute("INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 8
    old.close()
    new = sqlite3.connect(path)
    new.execute("INSERT INTO t(v) VALUES('x')")
    new.commit()
    new.close()


def test_immutable_sees_only_the_checkpoint(tmp_path):
    path = make_db(tmp_path / "app.db", rows=2, wal=True)
    holder = sqlite3.connect(path)
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("INSERT INTO t(v) VALUES('a')")
    holder.execute("INSERT INTO t(v) VALUES('b')")
    holder.commit()
    frozen = sqlite3.connect(f"file:{path}?immutable=1", uri=True)
    live = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    assert frozen.execute("SELECT count(*) FROM t").fetchone()[0] == 2
    assert live.execute("SELECT count(*) FROM t").fetchone()[0] == 4
    frozen.close()
    live.close()
    holder.close()


def test_synced_hot_journal_is_776_at_select(tmp_path):
    path = tmp_path / "app.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)",
                    [(f"r{i}" + "x" * 700,) for i in range(3000)])
    con.commit()
    con.close()
    code = "\n".join([
        "import sqlite3",
        f"con = sqlite3.connect({str(path)!r}, isolation_level=None)",
        "con.execute('BEGIN IMMEDIATE')",
        "con.execute('UPDATE t SET v = randomblob(700)')",
        "con.execute('COMMIT')",
    ])
    writer = subprocess.Popen([sys.executable, "-c", code])
    journal = pathlib.Path(str(path) + "-journal")
    magic = bytes.fromhex("d9d505f920a163d7")
    killed = False
    deadline = time.monotonic() + 20.0
    while writer.poll() is None and time.monotonic() < deadline:
        try:
            with open(journal, "rb") as handle:
                head = os.pread(handle.fileno(), 8, 0)
        except FileNotFoundError:
            continue
        if head == magic:
            try:
                os.kill(writer.pid, signal.SIGKILL)
                killed = True
            except ProcessLookupError:
                pass
            break
    writer.wait(timeout=10)
    assert killed and journal.exists()
    os.chmod(path, 0o444)
    con = sqlite3.connect(path)
    try:
        with pytest.raises(sqlite3.OperationalError) as caught:
            con.execute("SELECT count(*) FROM t").fetchone()
        assert caught.value.sqlite_errorcode == 776
        assert caught.value.sqlite_errorname == "SQLITE_READONLY_ROLLBACK"
        line = sqlguard.explain(caught.value, str(path), con)
        assert line.startswith("SQLITE_READONLY_ROLLBACK (776)")
        assert "hot journal" in line and "roll back" in sqlguard.FIXES["SQLITE_READONLY_ROLLBACK"]
    finally:
        con.close()
    os.chmod(path, 0o644)
    con = sqlite3.connect(path)                 # one writable open rolls the journal back
    assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 3000
    con.close()


def test_busy_snapshot_517_does_not_wait(tmp_path):
    path = make_db(tmp_path / "app.db", wal=True)
    first = sqlite3.connect(path, isolation_level=None, timeout=5)
    second = sqlite3.connect(path, isolation_level=None, timeout=0)
    try:
        first.execute("BEGIN")
        assert first.execute("SELECT count(*) FROM t").fetchone()[0] == 3
        second.execute("BEGIN")
        second.execute("INSERT INTO t(v) VALUES('b')")
        second.execute("COMMIT")
        started = time.perf_counter()
        with pytest.raises(sqlite3.OperationalError) as caught:
            first.execute("INSERT INTO t(v) VALUES('c')")
        elapsed = time.perf_counter() - started
        assert caught.value.sqlite_errorcode == 517
        assert caught.value.sqlite_errorname == "SQLITE_BUSY_SNAPSHOT"
        assert elapsed < 0.5                   # the timeout is 5 s; this error does not wait
        assert sqlguard.classify(caught.value) == "busy_snapshot"
        assert "ROLLBACK" in sqlguard.explain(caught.value, str(path))
        first.execute("ROLLBACK")
        first.execute("BEGIN")
        first.execute("INSERT INTO t(v) VALUES('c')")
        first.execute("COMMIT")
    finally:
        first.close()
        second.close()
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 5
    con.close()


def test_read_only_wal_sidecars_fail_preflight_and_write(tmp_path):
    path = make_db(tmp_path / "app.db", wal=True)
    code = "\n".join([
        "import sqlite3, time",
        f"con = sqlite3.connect({str(path)!r})",
        "con.execute('PRAGMA wal_autocheckpoint=0')",
        "con.execute(\"INSERT INTO t(v) VALUES('held')\")",
        "con.commit()",
        "print('ready', flush=True)",
        "time.sleep(60)",
    ])
    holder = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                              text=True)
    try:
        assert holder.stdout.readline().strip() == "ready"
        assert sqlguard.preflight(str(path))["ok"] is True
        for suffix in ("-wal", "-shm"):
            os.chmod(str(path) + suffix, 0o444)
        report = sqlguard.preflight(str(path))
        assert report["ok"] is False and report["problems"] == ["wal files"]
        con = sqlite3.connect(path, timeout=1)
        try:
            assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 4
            with pytest.raises(sqlite3.OperationalError) as caught:
                con.execute("INSERT INTO t(v) VALUES('x')")
                con.commit()
            assert caught.value.sqlite_errorcode == 8
            line = sqlguard.explain(caught.value, str(path), con)
            assert "-shm" in line and "not writable" in line
        finally:
            con.close()
    finally:
        holder.kill()
        holder.wait()
        for suffix in ("-wal", "-shm"):
            if os.path.exists(str(path) + suffix):
                os.chmod(str(path) + suffix, 0o644)


def test_read_only_wal_file_alone_is_named(tmp_path):
    path = make_db(tmp_path / "app.db", wal=True)
    code = "\n".join([
        "import sqlite3, time",
        f"con = sqlite3.connect({str(path)!r})",
        "con.execute('PRAGMA wal_autocheckpoint=0')",
        "con.execute(\"INSERT INTO t(v) VALUES('held')\")",
        "con.commit()",
        "print('ready', flush=True)",
        "time.sleep(60)",
    ])
    holder = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE,
                              text=True)
    try:
        assert holder.stdout.readline().strip() == "ready"
        os.chmod(str(path) + "-wal", 0o444)            # -shm stays writable
        report = sqlguard.preflight(str(path))
        assert report["ok"] is False and report["problems"] == ["wal files"]
        detail = next(c["detail"] for c in report["checks"] if c["name"] == "wal files")
        assert f"-wal mode 444, uid {os.geteuid()} NOT writable" in detail
        con = sqlite3.connect(path, timeout=1)
        try:
            assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 4
            with pytest.raises(sqlite3.OperationalError) as caught:
                con.execute("INSERT INTO t(v) VALUES('x')")
                con.commit()
            assert caught.value.sqlite_errorcode == 8
            line = sqlguard.explain(caught.value, str(path), con)
            assert "the -wal file is not writable" in line
            assert "-wal mode 444 NOT writable" in line
            cause_part = line.split(". Fix:")[0]
            assert "mode=ro" not in cause_part and "PRAGMA query_only" not in cause_part
        finally:
            con.close()
    finally:
        holder.kill()
        holder.wait()
        for suffix in ("-wal", "-shm"):
            if os.path.exists(str(path) + suffix):
                os.chmod(str(path) + suffix, 0o644)


def _probe_write(path):
    con = sqlite3.connect(path, isolation_level=None)
    try:
        con.executescript("BEGIN IMMEDIATE; CREATE TABLE _probe(x); ROLLBACK;")
        return None
    except sqlite3.OperationalError as exc:
        return exc
    finally:
        con.close()


def test_write_probe_detects_refusals_and_leaves_no_trace(tmp_path):
    path = make_db(tmp_path / "app.db")
    snapshot = path.read_bytes()
    assert _probe_write(path) is None
    assert path.read_bytes() == snapshot
    con = sqlite3.connect(path)
    tables = [row[0] for row in con.execute("SELECT name FROM sqlite_master")]
    assert tables == ["t"] and con.execute("SELECT count(*) FROM t").fetchone()[0] == 3
    assert con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    con.close()
    os.chmod(path, 0o444)
    exc = _probe_write(path)
    assert exc is not None and exc.sqlite_errorcode == 8
    assert sqlite3.connect(path).execute("PRAGMA quick_check").fetchone()[0] == "ok"
    os.chmod(path, 0o644)
    folder = tmp_path / "ro"
    folder.mkdir()
    frozen = make_db(folder / "app.db")
    os.chmod(folder, 0o555)
    try:
        exc = _probe_write(frozen)
        assert exc is not None and exc.sqlite_errorcode == 1544
        con = sqlite3.connect(frozen)
        assert con.execute("PRAGMA quick_check").fetchone()[0] == "ok"
        con.close()
    finally:
        os.chmod(folder, 0o755)
    con = sqlite3.connect(frozen)
    assert [row[0] for row in con.execute("SELECT name FROM sqlite_master")] == ["t"]
    con.close()


def test_diagnose_explains_the_directory(tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    path = make_db(folder / "app.db")
    os.chmod(folder, 0o555)
    try:
        exc = write_error(path)
        line = sqlguard.explain(exc, str(path))
        assert line.startswith("SQLITE_READONLY_DIRECTORY (1544)")
        assert "not writable" in line
        assert "SQLITE_CANTOPEN" not in line
    finally:
        os.chmod(folder, 0o755)
