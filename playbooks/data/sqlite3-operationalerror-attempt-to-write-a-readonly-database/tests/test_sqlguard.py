"""sqlguard.py: the codes, the filesystem checks and the sentences it produces."""
from __future__ import annotations

import json
import os
import sqlite3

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


def raise_write(path, uri=False):
    con = sqlite3.connect(f"file:{path}?{uri}" if uri else str(path), uri=bool(uri))
    try:
        con.execute("INSERT INTO t(v) VALUES('x')")
        con.commit()
    except sqlite3.OperationalError as exc:
        return exc, con
    con.close()
    raise AssertionError("the write succeeded")


def test_classify_names_every_family():
    for code, family in ((8, "readonly"), (1032, "readonly"), (1544, "readonly"),
                         (14, "cantopen"), (26, "notadb"), (5, "busy"), (1, "other")):
        exc = sqlite3.OperationalError("x")
        exc.sqlite_errorcode = code
        assert sqlguard.classify(exc) == family


def test_inspect_path_reads_mode_and_header(tmp_path):
    path = make_db(tmp_path / "app.db", wal=True)
    info = sqlguard.inspect_path(str(path))
    assert info["exists"] and info["writable"]
    assert info["header"] == "wal"
    assert info["mode"] == 0o644
    assert info["dir_writable"] is True


def test_inspect_path_for_missing_file(tmp_path):
    info = sqlguard.inspect_path(str(tmp_path / "missing.db"))
    assert info["exists"] is False
    assert info["header"] == "missing"
    assert info["dir_writable"] is True


def test_readonly_file_is_readonly_code_8(tmp_path):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    exc, con = raise_write(path)
    assert exc.sqlite_errorcode == 8
    assert exc.sqlite_errorname == "SQLITE_READONLY"
    assert str(exc) == "attempt to write a readonly database"
    report = sqlguard.diagnose(str(path), exc, con)
    assert report["class"] == "readonly"
    assert "not writable" in report["cause"]
    assert report["code"] == 8 and report["name"] == "SQLITE_READONLY"
    con.close()


def test_directory_is_readonly_code_1544(tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    path = make_db(folder / "app.db")
    os.chmod(folder, 0o555)
    try:
        exc, con = raise_write(path)
        assert exc.sqlite_errorcode == 1544
        assert exc.sqlite_errorname == "SQLITE_READONLY_DIRECTORY"
        assert str(exc) == "attempt to write a readonly database"
        line = sqlguard.explain(exc, str(path), con)
        assert line.startswith("SQLITE_READONLY_DIRECTORY (1544) on ")
        assert "directory" in line and "not writable" in line
        con.close()
    finally:
        os.chmod(folder, 0o755)


def test_mode_ro_and_query_only_are_code_8(tmp_path):
    path = make_db(tmp_path / "app.db")
    exc, con = raise_write(path, "mode=ro")
    assert exc.sqlite_errorcode == 8
    assert "read-only" in sqlguard.diagnose(str(path), exc, con)["cause"]
    con.close()
    con = sqlite3.connect(path)
    con.execute("PRAGMA query_only=ON")
    with pytest.raises(sqlite3.OperationalError) as caught:
        con.execute("INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 8
    report = sqlguard.diagnose(str(path), caught.value, con)
    assert report["query_only"] is True
    assert "query_only" in report["cause"]
    con.close()


def test_unlinked_file_is_dbmoved_1032(tmp_path):
    path = make_db(tmp_path / "app.db")
    con = sqlite3.connect(path)
    con.execute("SELECT count(*) FROM t").fetchone()
    os.unlink(path)
    with pytest.raises(sqlite3.OperationalError) as caught:
        con.execute("INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 1032
    assert "moved or unlinked" in sqlguard.explain(caught.value, str(path), con)
    con.close()


def test_connection_stays_readonly_after_chmod(tmp_path):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    con = sqlite3.connect(path)
    assert con.execute("SELECT count(*) FROM t").fetchone()[0] == 3
    os.chmod(path, 0o644)
    with pytest.raises(sqlite3.OperationalError) as caught:
        con.execute("INSERT INTO t(v) VALUES('x')")
    assert caught.value.sqlite_errorcode == 8
    con.close()
    fresh = sqlite3.connect(path)
    fresh.execute("INSERT INTO t(v) VALUES('x')")
    fresh.commit()
    fresh.close()


def test_preflight_file_and_directory(tmp_path):
    path = make_db(tmp_path / "app.db")
    assert sqlguard.preflight(str(path))["ok"] is True
    os.chmod(path, 0o444)
    report = sqlguard.preflight(str(path))
    assert report["ok"] is False and report["problems"] == ["database"]
    os.chmod(path, 0o644)
    os.chmod(tmp_path, 0o555)
    try:
        report = sqlguard.preflight(str(path))
        assert report["problems"] == ["directory"]
    finally:
        os.chmod(tmp_path, 0o755)


def test_preflight_missing_parent(tmp_path):
    report = sqlguard.preflight(str(tmp_path / "nope" / "app.db"))
    assert report["ok"] is False


def test_cli_exit_codes(tmp_path):
    path = make_db(tmp_path / "app.db")
    assert sqlguard.main([str(path)]) == 0
    os.chmod(path, 0o444)
    assert sqlguard.main([str(path)]) == 1
    assert sqlguard.main(["--json", str(path)]) == 1
    assert sqlguard.main([]) == 2


def test_diagnose_is_json_serialisable(tmp_path):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    exc, con = raise_write(path)
    text = json.dumps(sqlguard.diagnose(str(path), exc, con))
    assert '"name": "SQLITE_READONLY"' in text
    con.close()


def test_classify_family_and_plain_exceptions(tmp_path):
    for code in (8, 264, 520, 776, 1032, 1288, 1544):
        exc = sqlite3.OperationalError("x")
        exc.sqlite_errorcode = code
        assert sqlguard.classify(exc) == "readonly", code
    plain = RuntimeError("no sqlite attributes")
    assert sqlguard.classify(plain) == "other"
    info = sqlguard.inspect_path(str(tmp_path / "missing.db"))
    assert sqlguard.cause(plain, info) == "SQLite error code None"
    assert sqlguard.explain(plain) == "UNKNOWN (-): no sqlite attributes"
    line = sqlguard.explain(plain, str(tmp_path / "missing.db"))
    assert line.startswith("UNKNOWN (-) on ") and "SQLite error code None" in line


def test_fixes_cover_every_named_code():
    names = {name for name, _ in sqlguard.READONLY_FAMILY.values()}
    names |= set(sqlguard.OTHER_CODES.values())
    assert names <= set(sqlguard.FIXES)


def test_symlink_follows_the_target_mode(tmp_path):
    target = make_db(tmp_path / "real.db")
    link = tmp_path / "link.db"
    os.symlink(target, link)
    assert sqlguard.preflight(str(link))["ok"] is True
    os.chmod(target, 0o444)
    try:
        info = sqlguard.inspect_path(str(link))
        assert info["exists"] is True and info["mode"] == 0o444
        assert info["writable"] is False
        report = sqlguard.preflight(str(link))
        assert report["problems"] == ["database"]
    finally:
        os.chmod(target, 0o644)


def test_dangling_symlink_into_an_existing_directory(tmp_path):
    target = tmp_path / "later.db"
    link = tmp_path / "link.db"
    os.symlink(target, link)
    info = sqlguard.inspect_path(str(link))
    assert info["exists"] is False and info["dir_writable"] is True
    assert sqlguard.preflight(str(link))["ok"] is True
    con = sqlite3.connect(link)                 # SQLite creates the target through the link
    con.execute("CREATE TABLE t(x)")
    con.commit()
    con.close()
    assert target.exists()


def test_missing_parent_directory_is_reported(tmp_path):
    path = tmp_path / "nope" / "app.db"
    report = sqlguard.preflight(str(path))
    assert report["ok"] is False
    assert "database" in report["problems"] and "directory" in report["problems"]
    assert "writable: no (database, directory)" in sqlguard.render(str(path), report)
    assert sqlguard.main([str(path)]) == 1


def test_directory_path_and_device_file(tmp_path):
    report = sqlguard.preflight(str(tmp_path))
    assert report["ok"] is False and report["problems"] == ["database"]
    info = sqlguard.inspect_path(str(tmp_path))
    assert info["exists"] is True and info["is_file"] is False
    if os.path.exists("/dev/null"):
        device = sqlguard.inspect_path("/dev/null")
        assert device["exists"] is True and device["is_file"] is False


def test_classify_compares_the_primary_code_by_mask():
    for code, family in ((5, "busy"), (261, "busy"), (773, "busy"), (517, "busy_snapshot"),
                         (526, "cantopen"), (14, "cantopen"), (26, "notadb"), (999, "other")):
        exc = sqlite3.OperationalError("x")
        exc.sqlite_errorcode = code
        assert sqlguard.classify(exc) == family, code


def test_busy_snapshot_names_rollback_not_waiting():
    exc = sqlite3.OperationalError("database is locked")
    exc.sqlite_errorcode = 517
    exc.sqlite_errorname = "SQLITE_BUSY_SNAPSHOT"
    info = sqlguard.inspect_path("/nonexistent/app.db")
    text = sqlguard.cause(exc, info)
    assert "ROLLBACK" in text and "waiting does not help" in text
    assert "ROLLBACK" in sqlguard.FIXES["SQLITE_BUSY_SNAPSHOT"]
    assert sqlguard.fix_for("SQLITE_BUSY_SNAPSHOT", None) == sqlguard.FIXES["SQLITE_BUSY_SNAPSHOT"]


def test_fixes_cover_the_busy_family_too():
    names = {name for name, _ in sqlguard.READONLY_FAMILY.values()}
    names |= set(sqlguard.OTHER_CODES.values()) | set(sqlguard.BUSY_FAMILY.values())
    assert names <= set(sqlguard.FIXES)


def test_preflight_fails_when_wal_sidecars_are_read_only(tmp_path):
    path = make_db(tmp_path / "app.db", wal=True)
    holder = sqlite3.connect(path)             # keeps -wal and -shm on disk
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("INSERT INTO t(v) VALUES('w')")
    holder.commit()
    try:
        assert sqlguard.preflight(str(path))["ok"] is True
        for suffix in ("-wal", "-shm"):
            os.chmod(str(path) + suffix, 0o444)
        report = sqlguard.preflight(str(path))
        assert report["ok"] is False
        assert report["problems"] == ["wal files"], report["checks"]
        detail = next(c["detail"] for c in report["checks"] if c["name"] == "wal files")
        assert "NOT writable" in detail
        assert "writable: no (wal files)" in sqlguard.render(str(path), report)
        assert sqlguard.main([str(path)]) == 1
    finally:
        for suffix in ("-wal", "-shm"):
            if os.path.exists(str(path) + suffix):
                os.chmod(str(path) + suffix, 0o644)
        holder.close()


def test_owner_mismatch_asks_for_chown_not_chmod(tmp_path, monkeypatch):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    monkeypatch.setattr(sqlguard.os, "geteuid", lambda: 4242)
    info = sqlguard.inspect_path(str(path))
    assert info["euid"] == 4242 and info["uid"] == os.getuid()
    assert info["owner"] is False and info["dir_owner"] is False
    report = sqlguard.preflight(str(path))
    assert report["ok"] is False
    detail = next(c["detail"] for c in report["checks"] if c["name"] == "database")
    assert "not your uid 4242" in detail
    exc = sqlite3.OperationalError("attempt to write a readonly database")
    exc.sqlite_errorcode = 8
    exc.sqlite_errorname = "SQLITE_READONLY"
    diagnosis = sqlguard.diagnose(str(path), exc)
    assert "owned by uid" in diagnosis["cause"] and "chmod cannot help" in diagnosis["cause"]
    assert diagnosis["fix"].startswith("owned by another uid (file uid")
    assert "chown it to the service user or run as the owner" in diagnosis["fix"]
    line = sqlguard.explain(exc, str(path))
    assert "chown" in line and "chmod cannot help" in line


def test_busy_recovery_261_waits_but_snapshot_517_does_not():
    info = sqlguard.inspect_path("/nonexistent/app.db")
    recovery = sqlite3.OperationalError("database is locked")
    recovery.sqlite_errorcode = 261
    recovery.sqlite_errorname = "SQLITE_BUSY_RECOVERY"
    assert sqlguard.classify(recovery) == "busy"
    text = sqlguard.cause(recovery, info)
    assert "SQLITE_BUSY_RECOVERY" in text and "wait briefly" in text and "retry" in text
    fix = sqlguard.FIXES["SQLITE_BUSY_RECOVERY"]
    assert "wait briefly" in fix and "retry" in fix
    assert "do not wait" not in fix.lower()
    assert "SQLITE_BUSY_SNAPSHOT" in fix  # the contrast is named
    snapshot = sqlite3.OperationalError("database is locked")
    snapshot.sqlite_errorcode = 517
    snapshot.sqlite_errorname = "SQLITE_BUSY_SNAPSHOT"
    assert "waiting does not help" in sqlguard.cause(snapshot, info)
    assert "do not wait" in sqlguard.FIXES["SQLITE_BUSY_SNAPSHOT"].lower()
    timeout = sqlite3.OperationalError("database is locked")
    timeout.sqlite_errorcode = 773
    timeout.sqlite_errorname = "SQLITE_BUSY_TIMEOUT"
    assert "busy_timeout" in sqlguard.cause(timeout, info)


def test_uid0_owner_or_root_process_never_advises_running_as_uid0(tmp_path, monkeypatch):
    path = make_db(tmp_path / "app.db")
    os.chmod(path, 0o444)
    exc = sqlite3.OperationalError("attempt to write a readonly database")
    exc.sqlite_errorcode = 8
    exc.sqlite_errorname = "SQLITE_READONLY"
    info = sqlguard.inspect_path(str(path))
    info.update({"uid": 0, "owner": False, "writable": False, "mode": 0o644})
    text = sqlguard.cause(exc, info)
    fix = sqlguard.fix_for("SQLITE_READONLY", info)
    for line in (text, fix):
        assert "run as uid 0" not in line and "run as the owner" not in line
    assert "chown it to the service user" in text and "group permissions" in text
    assert "chown it to the service user" in fix
    monkeypatch.setattr(sqlguard.os, "geteuid", lambda: 0)
    root = sqlguard.inspect_path(str(path))
    assert root["euid"] == 0 and root["writable"] is False
    text = sqlguard.cause(exc, root)
    fix = sqlguard.fix_for("SQLITE_READONLY", root)
    assert "chown" in text and "group permissions" in text and "run as" not in text
    assert "chown" in fix and "run as the owner" not in fix
    report = sqlguard.preflight(str(path))
    detail = next(c["detail"] for c in report["checks"] if c["name"] == "database")
    assert "run as" not in detail and "chmod cannot help" not in detail
    directory = next(c["detail"] for c in report["checks"] if c["name"] == "directory")
    assert "run as" not in directory and "chmod cannot help" not in directory


def test_group_writable_owner_mismatch_gets_no_chmod_warning(tmp_path, monkeypatch):
    path = make_db(tmp_path / "app.db")
    monkeypatch.setattr(sqlguard.os, "geteuid", lambda: 4242)
    info = sqlguard.inspect_path(str(path))
    assert info["uid"] != 4242 and info["writable"] is True
    report = sqlguard.preflight(str(path))
    assert report["ok"] is True
    detail = next(c["detail"] for c in report["checks"] if c["name"] == "database")
    assert "lets this process write" in detail
    assert "chmod cannot help" not in detail and "chown" not in detail
    assert sqlguard.fix_for("SQLITE_READONLY", info) == sqlguard.FIXES["SQLITE_READONLY"]


def test_read_only_mount_path_asks_for_remount(tmp_path, monkeypatch):
    path = make_db(tmp_path / "app.db")

    class FakeStatVfs:
        f_flag = os.ST_RDONLY

    monkeypatch.setattr(sqlguard.os, "statvfs", lambda directory: FakeStatVfs())
    info = sqlguard.inspect_path(str(path))
    assert info["dir_readonly_mount"] is True and info["file_readonly_mount"] is True
    assert info["writable"] is False and info["dir_writable"] is False
    for code, name in ((8, "SQLITE_READONLY"), (1544, "SQLITE_READONLY_DIRECTORY")):
        exc = sqlite3.OperationalError("attempt to write a readonly database")
        exc.sqlite_errorcode = code
        exc.sqlite_errorname = name
        text = sqlguard.cause(exc, info)
        assert "read-only mount" in text and "mount -o remount,rw" in text, text
        assert '"$(findmnt -n -o TARGET -T ' in text and ")\") or fix" in text, text
    report = sqlguard.preflight(str(path))
    assert report["ok"] is False
    details = " | ".join(check["detail"] for check in report["checks"])
    assert "remount" in details
    for name in ("SQLITE_READONLY", "SQLITE_READONLY_DIRECTORY"):
        fix = sqlguard.fix_for(name, info)
        assert "remount" in fix and "chown" not in fix, fix
        assert 'mount -o remount,rw "$(findmnt -n -o TARGET -T ' in fix, fix
    # The base fix stays short; the remount line is added only when a mount is read-only.
    assert "remount" not in sqlguard.FIXES["SQLITE_READONLY"]
    assert "remount" not in sqlguard.FIXES["SQLITE_READONLY_DIRECTORY"]


def test_file_only_read_only_mount_is_detected(tmp_path, monkeypatch):
    """A database file bind-mounted :ro sits in a writable directory; statvfs on the file sees it."""
    path = make_db(tmp_path / "app.db")
    real_statvfs = os.statvfs

    class FakeStatVfs:
        f_flag = os.ST_RDONLY

    monkeypatch.setattr(sqlguard.os, "statvfs",
                        lambda target: FakeStatVfs() if os.path.abspath(str(target)) == str(path)
                        else real_statvfs(target))
    info = sqlguard.inspect_path(str(path))
    assert info["file_readonly_mount"] is True and info["dir_readonly_mount"] is False
    assert info["writable"] is False and info["dir_writable"] is True
    exc = sqlite3.OperationalError("attempt to write a readonly database")
    exc.sqlite_errorcode = 8
    exc.sqlite_errorname = "SQLITE_READONLY"
    text = sqlguard.cause(exc, info)
    assert "read-only mount" in text and 'mount -o remount,rw "$(findmnt -n -o TARGET -T ' \
        + str(path) + ')"' in text, text
    assert "chmod" not in text and "chown" not in text
    report = sqlguard.preflight(str(path))
    assert report["ok"] is False and report["problems"] == ["database"]
    detail = next(c["detail"] for c in report["checks"] if c["name"] == "database")
    assert "remount" in detail and 'mount -o remount,rw "$(findmnt -n -o TARGET -T ' \
        + str(path) + ')"' in detail
    fix = sqlguard.fix_for("SQLITE_READONLY", info)
    assert "remount" in fix and str(path) in fix and "chown" not in fix
    assert 'mount -o remount,rw "$(findmnt -n -o TARGET -T ' + str(path) + ')"' in fix
    line = sqlguard.explain(exc, str(path))
    assert "remount" in line and "chown" not in line


def test_read_only_mount_with_root_owned_file_advises_remount_not_chown(tmp_path, monkeypatch):
    path = make_db(tmp_path / "app.db")
    real_statvfs = os.statvfs

    class FakeStatVfs:
        f_flag = os.ST_RDONLY

    monkeypatch.setattr(sqlguard.os, "statvfs",
                        lambda target: FakeStatVfs() if os.path.abspath(str(target)) == str(path)
                        else real_statvfs(target))
    info = sqlguard.inspect_path(str(path))
    info.update({"uid": 0, "owner": False, "mode": 0o644})
    for name in ("SQLITE_READONLY", "SQLITE_READONLY_RECOVERY", "SQLITE_READONLY_ROLLBACK",
                 "SQLITE_CANTOPEN"):
        fix = sqlguard.fix_for(name, info)
        assert "remount" in fix and "chown" not in fix and "chmod" not in fix, fix
    # A read-only directory mount with a root-owned file and directory: remount only.
    monkeypatch.setattr(sqlguard.os, "statvfs", lambda target: FakeStatVfs())
    dir_info = sqlguard.inspect_path(str(path))
    dir_info.update({"uid": 0, "dir_uid": 0, "owner": False, "dir_owner": False,
                     "mode": 0o644, "dir_mode": 0o755})
    fix = sqlguard.fix_for("SQLITE_READONLY_DIRECTORY", dir_info)
    assert "remount" in fix and "chown" not in fix and "chmod" not in fix, fix


def test_preflight_on_read_only_mount_with_root_owned_paths_omits_chown(tmp_path, monkeypatch):
    """preflight on a read-only mount names the findmnt remount only, even for a uid 0 owner."""
    path = make_db(tmp_path / "app.db")

    class FakeStatVfs:
        f_flag = os.ST_RDONLY

    monkeypatch.setattr(sqlguard.os, "statvfs", lambda target: FakeStatVfs())
    info = sqlguard.inspect_path(str(path))
    info.update({"uid": 0, "dir_uid": 0, "owner": False, "dir_owner": False,
                 "mode": 0o644, "dir_mode": 0o755})
    monkeypatch.setattr(sqlguard, "inspect_path", lambda target: dict(info))
    report = sqlguard.preflight(str(path))
    assert report["ok"] is False
    for name in ("database", "directory"):
        detail = next(c["detail"] for c in report["checks"] if c["name"] == name)
        assert "remount" in detail and "findmnt -n -o TARGET -T " in detail, detail
        assert "chown" not in detail and "chmod cannot help" not in detail, detail
        assert "owned by" not in detail, detail
    # A root-owned file on a single-file :ro mount (writable directory) is the same: no chown.
    file_only = dict(info, dir_readonly_mount=False, file_readonly_mount=True, dir_writable=True)
    monkeypatch.setattr(sqlguard, "inspect_path", lambda target: dict(file_only))
    report = sqlguard.preflight(str(path))
    detail = next(c["detail"] for c in report["checks"] if c["name"] == "database")
    assert "remount" in detail and 'mount -o remount,rw "$(findmnt -n -o TARGET -T ' \
        + str(path) + ')"' in detail, detail
    assert "chown" not in detail and "chmod cannot help" not in detail, detail
    # The same root-owned file with an ordinary 0444 mode keeps the chown advice.
    normal = dict(info, dir_readonly_mount=False, file_readonly_mount=False, uid=0, mode=0o444)
    monkeypatch.setattr(sqlguard, "inspect_path", lambda target: dict(normal))
    detail = next(c["detail"] for c in sqlguard.preflight(str(path))["checks"]
                  if c["name"] == "database")
    assert "chown it to the service user" in detail, detail


def test_0555_directory_fix_has_no_mount_wording(tmp_path):
    folder = tmp_path / "ro"
    folder.mkdir()
    path = make_db(folder / "app.db")
    os.chmod(folder, 0o555)
    try:
        exc, con = raise_write(path)
        assert exc.sqlite_errorcode == 1544
        con.close()
        info = sqlguard.inspect_path(str(path))
        assert info["dir_readonly_mount"] is False and info["file_readonly_mount"] is False
        fix = sqlguard.fix_for("SQLITE_READONLY_DIRECTORY", info)
        assert "remount" not in fix and "mount -o" not in fix
        line = sqlguard.explain(exc, str(path))
        assert "remount" not in line and "mount -o" not in line and "not writable" in line
    finally:
        os.chmod(folder, 0o755)
