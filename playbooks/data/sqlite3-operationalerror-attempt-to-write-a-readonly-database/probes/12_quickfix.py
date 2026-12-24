"""Run the five Quick fix shell commands against a temporary /srv/app/app.db tree.

    python3 probes/12_quickfix.py     # writes results/12_quickfix.json

The commands are the five-line Quick fix block below and are replayed with
/srv/app rewritten to a temporary root. ls -ld, id, chown (a no-op here, the process owns the
files), chmod and the sqlite3 write probe run for four cases: a 0444 file, a 0555 directory,
a writable database, and the older layout with the database beside the folder. The probe line
carries `sudo -u app`, so a probe run as root after a root chown cannot pass by accident; the
replay checks that prefix and runs it as this process (the temporary files belong to it).
"""
from __future__ import annotations

import json
import os
import pathlib
import shlex
import shutil
import sqlite3
import stat
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "12_quickfix.json"
sys.path.insert(0, str(ROOT / "sandbox"))

SHELL_QUICKFIX = (
    "ls -ld /srv/app /srv/app/app.db /srv/app/app.db-wal /srv/app/app.db-shm\n"
    "id\n"
    "chown app:app /srv/app /srv/app/app.db /srv/app/app.db-wal /srv/app/app.db-shm   # st_uid is not your uid\n"
    "chmod u+rwx /srv/app && chmod u+rw /srv/app/app.db /srv/app/app.db-wal /srv/app/app.db-shm   # you own it\n"
    "sudo -u app sqlite3 /srv/app/app.db 'BEGIN IMMEDIATE; CREATE TABLE _probe(x); ROLLBACK;'   # a NEW connection after the fix")


def make_db(path: pathlib.Path, wal: bool = False, rows: int = 3) -> None:
    con = sqlite3.connect(path)
    if wal:
        con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    con.executemany("INSERT INTO t(v) VALUES(?)", [(f"r{i}",) for i in range(rows)])
    con.commit()
    con.close()


def snapshot(path: pathlib.Path) -> dict:
    con = sqlite3.connect(path)
    try:
        schema = con.execute("SELECT type, name, sql FROM sqlite_master ORDER BY name").fetchall()
        rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
        quick = con.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        con.close()
    return {"schema": [list(row) for row in schema], "rows": rows, "quick_check": quick}


def probe(path: pathlib.Path, sql: str) -> dict:
    """The last Quick fix line: one sqlite3 connection, the write probe, rollback."""
    con = sqlite3.connect(path, isolation_level=None)
    try:
        con.executescript(sql)
        return {"ok": True, "code": None, "name": None, "message": None}
    except sqlite3.Error as exc:
        return {"ok": False, "code": getattr(exc, "sqlite_errorcode", None),
                "name": getattr(exc, "sqlite_errorname", None), "message": str(exc)}
    finally:
        con.close()


class Replay:
    """Rewrites /srv/app to the temporary root and runs one command line."""

    def __init__(self, root: pathlib.Path) -> None:
        self.root = root

    def map(self, text: str) -> str:
        return text.replace("/srv/app", str(self.root / "srv" / "app"))

    def ls_ld(self, line: str) -> dict:
        paths = self.map(line).split()[2:]
        found, missing = {}, []
        for item in paths:
            if os.path.exists(item):
                st = os.stat(item)
                found[item.replace(str(self.root), "")] = {
                    "mode": oct(stat.S_IMODE(st.st_mode))[2:], "uid": st.st_uid,
                    "is_dir": stat.S_ISDIR(st.st_mode)}
            else:
                missing.append(item.replace(str(self.root), ""))
        return {"found": found, "missing": missing}

    def id(self) -> dict:
        return {"uid": os.getuid(), "euid": os.geteuid()}

    def chown(self, line: str) -> dict:
        # A no-op for the files this process owns; a second uid is unit-tested separately.
        paths = [p for p in self.map(line.split("#")[0]).split()[2:] if os.path.exists(p)]
        for item in paths:
            shutil.chown(item, user=os.getuid(), group=os.getgid())
        return {"chowned": [p.replace(str(self.root), "") for p in paths]}

    def chmod(self, line: str) -> dict:
        cleaned = self.map(line.split("#")[0])
        applied, missing = [], []
        for part in cleaned.split("&&"):
            tokens = shlex.split(part)
            assert tokens[0] == "chmod", tokens
            mode, targets = tokens[1], tokens[2:]
            add = 0
            for who, ops in (("u", mode.split("+")[1]),):
                assert who == "u"
                if "r" in ops:
                    add |= stat.S_IRUSR
                if "w" in ops:
                    add |= stat.S_IWUSR
                if "x" in ops:
                    add |= stat.S_IXUSR
            for target in targets:
                if os.path.exists(target):
                    current = stat.S_IMODE(os.stat(target).st_mode)
                    os.chmod(target, current | add)
                    applied.append(target.replace(str(self.root), ""))
                else:
                    missing.append(target.replace(str(self.root), ""))
        return {"applied": applied, "missing": missing}

    def sqlite3(self, line: str) -> dict:
        tokens = shlex.split(self.map(line.split("#")[0]))
        if tokens[0] == "sudo":
            assert tokens[1:3] == ["-u", "app"], tokens
            tokens = tokens[3:]
        assert tokens[0] == "sqlite3", tokens
        db, sql = tokens[1], tokens[2]
        return probe(pathlib.Path(db), sql)


def case_file_0444(replay: Replay, lines: list[str]) -> dict:
    folder = replay.root / "srv" / "app"
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "app.db"
    make_db(db)
    os.chmod(db, 0o444)
    before = snapshot(db)
    ls = replay.ls_ld(lines[0])
    first = replay.sqlite3(lines[4])
    chmod = replay.chmod(lines[3])
    second = replay.sqlite3(lines[4])
    after = snapshot(db)
    return {"ls": ls, "id": replay.id(), "probe_before_fix": first, "chmod": chmod,
            "probe_after_fix": second, "unchanged_after_probe": before == after,
            "mode_after": oct(stat.S_IMODE(os.stat(db).st_mode))[2:],
            "ok": (not first["ok"] and first["code"] == 8 and second["ok"]
                   and before == after and ls["missing"] == ["/srv/app/app.db-wal",
                                                             "/srv/app/app.db-shm"])}


def case_dir_0555(replay: Replay, lines: list[str]) -> dict:
    folder = replay.root / "srv" / "app"
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "app.db"
    make_db(db)
    os.chmod(folder, 0o555)
    before = snapshot(db)
    first = replay.sqlite3(lines[4])
    chmod = replay.chmod(lines[3])
    second = replay.sqlite3(lines[4])
    after = snapshot(db)
    return {"probe_before_fix": first, "chmod": chmod, "probe_after_fix": second,
            "unchanged_after_probe": before == after,
            "dir_mode_after": oct(stat.S_IMODE(os.stat(folder).st_mode))[2:],
            "ok": (not first["ok"] and first["code"] == 1544 and second["ok"]
                   and before == after)}


def case_writable(replay: Replay, lines: list[str]) -> dict:
    folder = replay.root / "srv" / "app"
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "app.db"
    make_db(db)
    before = snapshot(db)
    ls = replay.ls_ld(lines[0])
    result = replay.sqlite3(lines[4])
    after = snapshot(db)
    return {"ls": ls, "probe": result, "unchanged_after_probe": before == after,
            "quick_check": after["quick_check"],
            "ok": result["ok"] and before == after and after["quick_check"] == "ok"}


def case_wal_sidecars(replay: Replay, lines: list[str]) -> dict:
    folder = replay.root / "srv" / "app"
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "app.db"
    make_db(db, wal=True)
    holder = sqlite3.connect(db)
    holder.execute("PRAGMA wal_autocheckpoint=0")
    holder.execute("INSERT INTO t(v) VALUES('held')")
    holder.commit()
    try:
        ls = replay.ls_ld(lines[0])
        result = replay.sqlite3(lines[4])
    finally:
        holder.close()
    return {"ls": ls, "probe": result,
            "ok": result["ok"] and ls["missing"] == [] and len(ls["found"]) == 4}


def case_old_layout(replay: Replay, lines: list[str]) -> dict:
    """The older block chmodded /srv/app while the database sat at /srv/app.db."""
    outer = replay.root / "srv"
    folder = outer / "app"
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o555)
    old_db = outer / "app.db"
    make_db(old_db)
    os.chmod(old_db, 0o444)
    old_probe = lines[4].replace("/srv/app/app.db", "/srv/app.db")
    first = replay.sqlite3(old_probe)
    os.chmod(folder, 0o755)             # what chmod u+rwx on the wrong folder changes
    still = replay.sqlite3(old_probe)
    new_replay = Replay(replay.root / "newdb")
    new_db = new_replay.root / "srv" / "app" / "app.db"
    new_db.parent.mkdir(parents=True, exist_ok=True)
    make_db(new_db)
    os.chmod(new_db, 0o444)
    first_new = new_replay.sqlite3(lines[4])
    os.chmod(new_db, 0o644)
    ok_new = new_replay.sqlite3(lines[4])
    return {"old_db_mode_still": oct(stat.S_IMODE(os.stat(old_db).st_mode))[2:],
            "probe_before": first, "probe_after_chmodding_the_unrelated_folder": still,
            "new_layout_probe_before": first_new, "new_layout_probe_after_chmod": ok_new,
            "ok": (first["code"] == 8 and still["code"] == 8
                   and not first_new["ok"] and ok_new["ok"])}


def main() -> int:
    block = SHELL_QUICKFIX
    lines = block.splitlines()
    paths = ["/srv/app", "/srv/app/app.db", "/srv/app/app.db-wal", "/srv/app/app.db-shm"]

    def path_tokens(line: str) -> list[str]:
        return [token for token in shlex.split(line.split("#")[0]) if token.startswith("/")]

    segments = [shlex.split(part) for part in lines[3].split("#")[0].split("&&")]
    checks = {
        "five_lines": len(lines) == 5,
        "ls_dir_and_db": lines[0].startswith("ls -ld") and path_tokens(lines[0]) == paths,
        "id_line": lines[1] == "id",
        "chown_dir_and_db": segments and path_tokens(lines[2]) == paths,
        "chmod_dir_and_db": ([part[1:] for part in segments]
                             == [["u+rwx", "/srv/app"], ["u+rw", "/srv/app/app.db",
                                                         "/srv/app/app.db-wal",
                                                         "/srv/app/app.db-shm"]]),
        "probe_command": "BEGIN IMMEDIATE; CREATE TABLE _probe(x); ROLLBACK;" in lines[4],
        "probe_as_service_user": lines[4].startswith("sudo -u app sqlite3 /srv/app/app.db "),
        "probe_db_path": path_tokens(lines[4])[:1] == ["/srv/app/app.db"],
        "new_connection": "a NEW connection" in lines[4],
        "no_quick_check": "quick_check" not in block,
        "old_path_gone": "/srv/app.db" not in block,
        "every_path_under_srv_app": all(
            token == "/srv/app" or token.startswith("/srv/app/")
            for line in lines for token in path_tokens(line)),
    }
    root = pathlib.Path(tempfile.mkdtemp(prefix="tb-quickfix-"))
    try:
        cases = {
            "file_0444": case_file_0444(Replay(root / "a"), lines),
            "dir_0555": case_dir_0555(Replay(root / "b"), lines),
            "writable": case_writable(Replay(root / "c"), lines),
            "wal_sidecars": case_wal_sidecars(Replay(root / "d"), lines),
            "old_layout": case_old_layout(Replay(root / "e"), lines),
        }
    finally:
        shutil.rmtree(root, ignore_errors=True)
    payload = {
        "block": block, "lines": lines, "checks": checks, "cases": cases,
        "simulated_root": "temporary directory with /srv/app mapped inside it",
        "note": "chown is a no-op in the replay (the process owns the staged files); the "
                "second-uid branch is unit-tested with a substituted euid in tests/test_sqlguard.py",
        "all_ok": all(checks.values()) and all(case["ok"] for case in cases.values()),
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, found in checks.items():
        print(f"  check {name}: {'ok' if found else 'FAIL'}")
    for name, case in cases.items():
        print(f"  case {name}: {'ok' if case['ok'] else 'FAIL'}")
    print("quickfix simulation:", "all ok" if payload["all_ok"] else "FAILED")
    return 0 if payload["all_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
