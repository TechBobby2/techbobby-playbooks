"""quickfix.write(): one call, and the one log line it prints on each SQLite failure."""
from __future__ import annotations

import os
import sqlite3

import pytest

import quickfix


def make_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"r{i}",) for i in range(3)])
    con.commit()
    con.close()
    return path


def test_write_returns_rowcount(tmp_path):
    path = make_db(tmp_path / "app.db")
    assert quickfix.write(str(path), "INSERT INTO t(v) VALUES(?)", ("new",)) == 1
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 4
    con.close()


def test_write_logs_cause_and_reraises(tmp_path, capsys):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    with pytest.raises(sqlite3.OperationalError) as caught:
        quickfix.write(str(path), "INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 8
    line = capsys.readouterr().out.strip()
    assert line.startswith("SQLITE_READONLY (8) on ")
    assert "attempt to write a readonly database" in line
    assert "Fix:" in line


def test_write_logs_directory_cause(tmp_path, capsys):
    folder = tmp_path / "ro"
    folder.mkdir()
    path = make_db(folder / "app.db")
    os.chmod(folder, 0o555)
    try:
        with pytest.raises(sqlite3.OperationalError):
            quickfix.write(str(path), "INSERT INTO t(v) VALUES('x')")
        line = capsys.readouterr().out.strip()
        assert "SQLITE_READONLY_DIRECTORY (1544)" in line
        assert "not writable" in line
    finally:
        os.chmod(folder, 0o755)


def test_write_logs_connect_failure_14(tmp_path, capsys):
    missing = tmp_path / "nope" / "app.db"
    with pytest.raises(sqlite3.OperationalError) as caught:
        quickfix.write(str(missing), "INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 14
    line = capsys.readouterr().out.strip()
    assert line.startswith("SQLITE_CANTOPEN (14) on ")
    assert "does not exist" in line
    assert "Fix:" in line


def test_write_logs_notadb_26(tmp_path, capsys):
    path = tmp_path / "notes.txt"
    path.write_text("hello world\n" * 20, encoding="utf-8")
    with pytest.raises(sqlite3.DatabaseError) as caught:
        quickfix.write(str(path), "INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 26
    line = capsys.readouterr().out.strip()
    assert line.startswith("SQLITE_NOTADB (26) on ")
    assert "not a SQLite database" in line
    assert "Fix:" in line


def test_write_logs_busy_at_commit_5_and_rolls_back(tmp_path, capsys):
    path = make_db(tmp_path / "app.db")
    reader = sqlite3.connect(path, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM t").fetchone()      # holds a SHARED lock
    try:
        with pytest.raises(sqlite3.OperationalError) as caught:
            quickfix.write(str(path), "INSERT INTO t(v) VALUES('x')", timeout=0)
        assert caught.value.sqlite_errorcode == 5
        assert caught.value.sqlite_errorname == "SQLITE_BUSY"
        line = capsys.readouterr().out.strip()
        assert line.startswith("SQLITE_BUSY (5) on ")
        assert "holds the lock" in line
        assert "Fix:" in line
    finally:
        reader.execute("ROLLBACK")
        reader.close()
    # The failed transaction was rolled back, so the same row count is still 3 and a retry works.
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 3
    con.close()
    assert quickfix.write(str(path), "INSERT INTO t(v) VALUES('x')", timeout=0) == 1
