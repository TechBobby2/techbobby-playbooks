"""sqlguard.py: say which permission turned a SQLite write into 'attempt to write a readonly database'.

    report = diagnose(path, exc, conn)     # dict: code, name, cause, fix, filesystem state
    print(explain(exc, path, conn))        # one log line
    python3 sqlguard.py /path/to/app.db    # preflight, exit 1 when a write will fail
"""
from __future__ import annotations

import json
import os
import sqlite3
import stat
import sys

# The extended result codes that share the message "attempt to write a readonly database".
READONLY_FAMILY = {
    8: ("SQLITE_READONLY",
        "the connection has no write permission: a read-only file, a read-only sidecar, "
        "mode=ro, PRAGMA query_only, or a read-only open"),
    264: ("SQLITE_READONLY_RECOVERY",
          "a WAL file needs recovery but only read access is available"),
    520: ("SQLITE_READONLY_CANTLOCK",
          "the -shm file is read-only, so a WAL read lock cannot be taken"),
    776: ("SQLITE_READONLY_ROLLBACK",
          "a hot journal needs rolling back and the database is read-only"),
    1032: ("SQLITE_READONLY_DBMOVED",
           "the database file was moved or unlinked after the connection opened"),
    1288: ("SQLITE_READONLY_CANTINIT",
           "the -shm shared memory cannot be initialised for writing"),
    1544: ("SQLITE_READONLY_DIRECTORY",
           "the directory is not writable, so the journal or -shm file cannot be created"),
}
OTHER_CODES = {5: "SQLITE_BUSY", 14: "SQLITE_CANTOPEN", 26: "SQLITE_NOTADB"}
# Extended codes whose primary code (code & 0xFF) is SQLITE_BUSY (5).
# 517 SNAPSHOT never waits; 261 RECOVERY is the one busy code a brief wait and retry helps.
BUSY_FAMILY = {261: "SQLITE_BUSY_RECOVERY", 517: "SQLITE_BUSY_SNAPSHOT", 773: "SQLITE_BUSY_TIMEOUT"}

FIXES = {
    "SQLITE_READONLY": "make the file (and its -wal/-shm) writable; if st_uid is not your uid, "
                       "chown it to the service user or adjust group permissions; drop "
                       "mode=ro and PRAGMA query_only, then open a NEW connection",
    "SQLITE_READONLY_DIRECTORY": "if the directory has another owner, chown it to the service "
                                 "user or adjust group permissions; otherwise chmod u+w the "
                                 "directory (or move the database to a writable one); then "
                                 "reconnect",
    "SQLITE_READONLY_DBMOVED": "reopen the database at its current path and stop writing "
                               "through the old connection",
    "SQLITE_READONLY_RECOVERY": "open the database read-write once so SQLite can recover the "
                                "WAL, or restore the -wal/-shm pair",
    "SQLITE_READONLY_CANTLOCK": "make the -shm file writable or stop sharing it read-only",
    "SQLITE_READONLY_ROLLBACK": "open the database read-write once so the hot journal can "
                                "roll back, then reconnect",
    "SQLITE_READONLY_CANTINIT": "remove the stale -shm file with every connection closed",
    "SQLITE_CANTOPEN": "check the path exists, its parent directory is writable and the file "
                       "is readable; for WAL a writable directory or an existing writable -wal "
                       "and -shm are needed",
    "SQLITE_NOTADB": "point the connection at a SQLite database, not at another file",
    "SQLITE_BUSY": "another connection holds the write lock and busy_timeout expired; wait "
                   "briefly, then retry the transaction",
    "SQLITE_BUSY_SNAPSHOT": "do not wait: a writer committed after this transaction read; "
                            "ROLLBACK and run the transaction again on a fresh snapshot",
    "SQLITE_BUSY_RECOVERY": "another process is recovering the WAL after a crash: wait briefly "
                            "and retry (a busy handler or busy_timeout can wait it out); "
                            "unlike SQLITE_BUSY_SNAPSHOT this one does clear "
                            "by itself",
    "SQLITE_BUSY_TIMEOUT": "the write lock was not granted within busy_timeout; retry after a "
                           "short backoff",
}


def _owner_advice(uid, euid) -> str:
    """The one action a non-owner has; a root-owned path or a root process never suggests
    running as uid 0: those cases chown the path to the service user or widen the group."""
    if euid == 0:
        return ("you are running as uid 0: chown it to uid %s (the service user) or adjust "
                "group permissions" % uid)
    if uid == 0:
        return ("chmod cannot help; chown it to the service user or adjust group permissions "
                "(uid 0 is root)")
    return "chmod cannot help; chown it to uid %s or run as that uid" % uid


def _ro_mount(directory: str) -> bool:
    """True when the filesystem holding the directory is mounted read-only (EROFS)."""
    try:
        return bool(os.statvfs(directory).f_flag & os.ST_RDONLY)
    except OSError:
        return False


def _owner(uid, euid, writable=None) -> str:
    """How to name an owner: the chmod warning only when this process cannot write."""
    if uid is None:
        return "uid unknown"
    if uid == euid:
        return "uid %s" % uid
    if writable:
        return "uid %s (not your uid %s, but the mode lets this process write)" % (uid, euid)
    if euid == 0:
        return ("uid %s (you are uid 0: chown it to uid %s or adjust group permissions)"
                % (uid, uid))
    if uid == 0:
        return ("uid 0 (root-owned: chmod cannot help; chown it to the service user or adjust "
                "group permissions)")
    return ("uid %s (not your uid %s: chmod cannot help; chown it to the service user or "
            "adjust group permissions)" % (uid, euid))


def inspect_path(path: str) -> dict:
    """Filesystem facts for a database path: modes, owner, -wal/-shm files, header journal byte."""
    absolute = os.path.abspath(path)
    directory = os.path.dirname(absolute)
    euid = os.geteuid()
    ro_mount = _ro_mount(directory)
    info = {"path": absolute, "exists": False, "is_file": False, "size": 0, "mode": None,
            "uid": None, "euid": euid, "owner": False, "writable": False, "dir": directory,
            "dir_mode": None, "dir_uid": None, "dir_owner": False,
            "dir_readonly_mount": ro_mount, "file_readonly_mount": False,
            "dir_writable": (not ro_mount) and os.access(directory, os.W_OK | os.X_OK),
            "wal": False, "shm": False,
            "journal_file": False, "header": "missing", "wal_mode": None, "wal_uid": None,
            "wal_writable": None, "shm_mode": None, "shm_uid": None, "shm_writable": None}
    try:
        dir_stat = os.stat(directory)
        info["dir_mode"] = stat.S_IMODE(dir_stat.st_mode)
        info["dir_uid"] = dir_stat.st_uid
        info["dir_owner"] = dir_stat.st_uid == euid
    except OSError:
        pass
    try:
        file_stat = os.stat(absolute)
    except FileNotFoundError:
        return info
    file_ro_mount = _ro_mount(absolute)
    info.update({"exists": True, "is_file": stat.S_ISREG(file_stat.st_mode),
                 "size": file_stat.st_size, "mode": stat.S_IMODE(file_stat.st_mode),
                 "uid": file_stat.st_uid, "owner": file_stat.st_uid == euid,
                 "file_readonly_mount": file_ro_mount,
                 "writable": (not ro_mount) and (not file_ro_mount)
                 and os.access(absolute, os.W_OK)})
    for suffix, key in (("-wal", "wal"), ("-shm", "shm"), ("-journal", "journal_file")):
        candidate = absolute + suffix
        if os.path.exists(candidate):
            info[key] = True
            if key in ("wal", "shm"):
                try:
                    side = os.stat(candidate)
                    info[key + "_mode"] = stat.S_IMODE(side.st_mode)
                    info[key + "_uid"] = side.st_uid
                    info[key + "_writable"] = os.access(candidate, os.W_OK)
                except OSError:
                    pass
    try:
        with open(absolute, "rb") as handle:
            header = handle.read(100)
    except OSError:
        return info
    if len(header) >= 20 and header[:16] == b"SQLite format 3\x00":
        info["header"] = "wal" if header[18] == 2 else "delete"
    elif not header and info["size"] == 0:
        info["header"] = "empty"
    elif header:
        info["header"] = "not-a-database"
    return info


def classify(exc: BaseException) -> str:
    """Name the family of a sqlite3 error from the code Python attaches to it.

    Extended codes are compared by their primary code (code & 0xFF): 517 is BUSY_SNAPSHOT,
    whose primary code 5 is SQLITE_BUSY, but it is classified apart because waiting does not
    help it.
    """
    code = getattr(exc, "sqlite_errorcode", None)
    if code in READONLY_FAMILY:
        return "readonly"
    if code is None:
        return "other"
    primary = code & 0xFF
    if primary == 5:
        return "busy_snapshot" if code == 517 else "busy"
    if primary == 14:
        return "cantopen"
    if primary == 26:
        return "notadb"
    return "other"


def cause(exc: BaseException, info: dict, query_only_on: bool | None = None) -> str:
    """The sentence that separates a file mode, an owner, a directory and a stale open."""
    code = getattr(exc, "sqlite_errorcode", None)
    euid = info.get("euid")
    if code == 1544:
        if info.get("dir_readonly_mount"):
            return ("the directory %s is on a read-only mount, so the journal or -shm file "
                    "cannot be created: remount it read-write "
                    "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") or fix "
                    "the host volume mount" % (info["dir"], info["dir"]))
        owner = ""
        if info.get("dir_uid") not in (None, euid):
            owner = ", owned by %s" % _owner(info["dir_uid"], euid,
                                               info.get("dir_writable"))
        return ("the directory %s (mode %s%s) is not writable by uid %s, so the journal or "
                "-shm file cannot be created"
                % (info["dir"], oct(info["dir_mode"] or 0)[2:], owner, euid))
    if code == 1032:
        return "the database file was moved or unlinked after the connection opened"
    if code == 776:
        return ("a hot journal is waiting to roll back and the database is read-only: open it "
                "read-write once, then reconnect")
    if code == 264:
        return "a WAL file needs recovery but this connection has only read access"
    if code == 520:
        return "the -shm file is read-only, so a WAL lock cannot be taken"
    if code == 1288:
        return "the -shm shared memory cannot be initialised for writing"
    if code == 8:
        if query_only_on:
            return "PRAGMA query_only is ON for this connection"
        if not info["exists"]:
            return "the database file no longer exists at this path"
        if info.get("dir_readonly_mount"):
            return ("the directory %s is on a read-only mount, so the file cannot be written: "
                    "remount it read-write "
                    "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") or fix the host "
                    "volume mount" % (info["dir"], info["dir"]))
        if info.get("file_readonly_mount"):
            return ("the database file %s is on a read-only mount, so it cannot be written: "
                    "remount it read-write "
                    "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") or fix the host "
                    "volume mount" % (info["path"], info["path"]))
        if not info["writable"]:
            if info.get("uid") is not None and info["uid"] != euid:
                return ("the database file is owned by uid %s (mode %s) and uid %s cannot write "
                        "it: %s"
                        % (info["uid"], oct(info["mode"] or 0)[2:], euid,
                           _owner_advice(info["uid"], euid)))
            return ("the database file mode %s is not writable by uid %s (you own it, so the "
                    "mode is the cause: chmod u+w the file)"
                    % (oct(info["mode"] or 0)[2:], euid))
        if info.get("header") == "wal":
            blocked = [key for key in ("wal", "shm")
                       if info.get(key) and info.get(key + "_writable") is False]
            if blocked:
                parts = []
                for key in ("wal", "shm"):
                    if info.get(key):
                        parts.append("-%s mode %s%s" % (
                            key, oct(info.get(key + "_mode") or 0)[2:],
                            " NOT writable" if info.get(key + "_writable") is False else ""))
                    else:
                        parts.append("-%s missing" % key)
                named = " and ".join("-" + key for key in blocked)
                return ("the %s file is not writable by uid %s (%s): make every existing "
                        "-wal/-shm writable or open the database writable once, then reconnect"
                        % (named, euid, "; ".join(parts)))
        return ("the connection is read-only (mode=ro, PRAGMA query_only, or it was opened "
                "when the file was not writable); reconnect after the fix")
    if code == 517:
        return ("SQLITE_BUSY_SNAPSHOT: another connection committed after this transaction "
                "read, so its snapshot is stale; waiting does not help - ROLLBACK and run the "
                "transaction again on a fresh snapshot")
    if code is not None and (code & 0xFF) == 14:
        if not info["exists"]:
            return "the database file does not exist and it cannot be created there"
        if not info["writable"]:
            if info.get("uid") is not None and info["uid"] != euid:
                return ("the database file is owned by uid %s (mode %s) and uid %s cannot read "
                        "or write it: %s"
                        % (info["uid"], oct(info["mode"] or 0)[2:], euid,
                           _owner_advice(info["uid"], euid)))
            return "the database file mode %s cannot be read or written by uid %s" % (
                oct(info["mode"] or 0)[2:], euid)
        return ("SQLite could not open the database or its -wal/-shm files; check the "
                "directory %s" % info["dir"])
    if code is not None and (code & 0xFF) == 26:
        return "the file is not a SQLite database (its header is not 'SQLite format 3')"
    if code is not None and (code & 0xFF) == 5:
        name = getattr(exc, "sqlite_errorname", None) or "SQLITE_BUSY"
        if code == 261:
            return ("SQLITE_BUSY_RECOVERY: another process is recovering the WAL after a "
                    "crash; wait briefly for the recovery to finish, then retry the transaction")
        if code == 773:
            return ("SQLITE_BUSY_TIMEOUT: the write lock was not granted within busy_timeout; "
                    "retry after a short backoff")
        return "%s: another connection holds the lock and busy_timeout expired" % name
    return "SQLite error code %s" % code


def fix_for(name: str | None, info: dict | None) -> str | None:
    """The fix line for a code name: a read-only mount gets the remount step only (chown
    would fail there too); otherwise the owner prefix appears only when another uid owns an
    object this process cannot write, and a writable group-owned path gets the plain fix."""
    fix = FIXES.get(name) if name else None
    if not fix or not info:
        return fix
    if info.get("file_readonly_mount") or info.get("dir_readonly_mount"):
        if name in ("SQLITE_READONLY", "SQLITE_READONLY_DIRECTORY", "SQLITE_READONLY_RECOVERY",
                    "SQLITE_READONLY_ROLLBACK", "SQLITE_READONLY_CANTLOCK",
                    "SQLITE_READONLY_CANTINIT", "SQLITE_CANTOPEN"):
            target = info.get("path") if info.get("file_readonly_mount") else info.get("dir")
            return ("the filesystem is mounted read-only: remount it rw "
                    "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") or fix the host "
                    "volume mount; then reconnect" % target)
    euid = info.get("euid")
    owned = []
    if (info.get("exists") and info.get("uid") is not None and info["uid"] != euid
            and not info.get("writable")):
        owned.append(("file uid %s" % info["uid"], info["uid"]))
    if (info.get("dir_uid") is not None and info["dir_uid"] != euid
            and not info.get("dir_writable")):
        owned.append(("directory uid %s" % info["dir_uid"], info["dir_uid"]))
    for key in ("wal", "shm"):
        if (info.get(key) and info.get(key + "_uid") is not None
                and info[key + "_uid"] != euid and not info.get(key + "_writable")):
            owned.append(("-%s uid %s" % (key, info[key + "_uid"]), info[key + "_uid"]))
    if not owned:
        return fix
    labels = ", ".join(label for label, _ in owned)
    uids = [uid for _, uid in owned]
    if euid == 0:
        advice = ("you are uid 0: chown it to the service user or adjust group permissions")
    elif 0 in uids:
        advice = ("chown it to the service user or adjust group permissions (uid 0 is root; "
                  "do not run the service as root)")
    else:
        advice = "chown it to the service user or run as the owner"
    return ("owned by another uid (%s, yours is %s): %s; %s" % (labels, euid, advice, fix))



def preflight(path: str) -> dict:
    """Check before a write whether this process can write the database and its WAL sidecars."""
    info = inspect_path(path)
    euid = info["euid"]
    # On a read-only mount the remount step is the only advice: chown would fail there too.
    read_only = bool(info.get("file_readonly_mount") or info.get("dir_readonly_mount"))
    checks = []
    if info["exists"]:
        db_ok = bool(info["is_file"] and info["writable"])
        detail = "file mode %s, %s" % (
            oct(info["mode"] or 0)[2:],
            "uid %s" % info["uid"] if read_only
            else _owner(info["uid"], euid, info["writable"]))
        if not db_ok and read_only:
            target = info["path"] if info.get("file_readonly_mount") else info["dir"]
            detail += ("; the filesystem is mounted read-only: remount it rw "
                       "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") "
                       "or fix the host volume mount" % target)
        checks.append({"name": "database", "ok": db_ok, "detail": detail})
    else:
        detail = "missing; the directory must be writable to create it"
        if (not read_only and info["dir_uid"] is not None and info["dir_uid"] != euid
                and not info["dir_writable"]):
            detail += "; the directory is owned by %s" % _owner(
                info["dir_uid"], euid, info["dir_writable"])
        if not info["dir_writable"] and info.get("dir_readonly_mount"):
            detail += ("; the filesystem is mounted read-only: remount it rw "
                       "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") "
                       "or fix the host volume mount" % info["dir"])
        checks.append({"name": "database", "ok": bool(info["dir_writable"]), "detail": detail})
    sidecars = []
    for key in ("wal", "shm"):
        if info[key]:
            sidecars.append({"key": key, "mode": info.get(key + "_mode"),
                             "uid": info.get(key + "_uid"), "writable": info.get(key + "_writable")})
    sidecars_ok = all(sidecar["writable"] for sidecar in sidecars)
    wal_ready = info["header"] == "wal" and info["wal"] and info["shm"] and sidecars_ok
    dir_needed = not wal_ready
    dir_detail = ("%s (mode %s, %s) %s" % (
        info["dir"], oct(info["dir_mode"] or 0)[2:],
        "uid %s" % info["dir_uid"] if read_only
        else _owner(info["dir_uid"], euid, info["dir_writable"]),
        "is writable" if info["dir_writable"] else "is not writable")
        if dir_needed else
        "-wal and -shm exist and are writable, so the directory is not needed")
    if dir_needed and not info["dir_writable"] and info.get("dir_readonly_mount"):
        dir_detail += (": on a read-only mount, remount it rw "
                       "(mount -o remount,rw \"$(findmnt -n -o TARGET -T %s)\") "
                       "or fix the host volume mount" % info["dir"])
    checks.append({"name": "directory", "ok": bool(info["dir_writable"] or not dir_needed),
                   "detail": dir_detail})
    if info["header"] == "wal":
        parts = []
        for key in ("wal", "shm"):
            if info[key]:
                parts.append("-%s mode %s, uid %s%s" % (
                    key, oct(info.get(key + "_mode") or 0)[2:], info.get(key + "_uid"),
                    "" if info.get(key + "_writable") else " NOT writable"))
            else:
                parts.append("-%s missing" % key)
        if sidecars and not sidecars_ok:
            checks.append({"name": "wal files", "ok": False,
                           "detail": "exists: %s; a sidecar that exists is not writable by uid "
                                     "%s - make it writable, or close every connection and let "
                                     "SQLite remove it" % ("; ".join(parts), euid)})
        else:
            checks.append({"name": "wal files", "ok": bool(wal_ready or info["dir_writable"]),
                           "detail": "exists: %s" % "; ".join(parts)})
    if info["header"] == "not-a-database":
        checks.append({"name": "header", "ok": False, "detail": "not a SQLite header"})
    problems = [check["name"] for check in checks if not check["ok"]]
    return {"ok": not problems, "path": info["path"], "info": info, "checks": checks,
            "problems": problems}


def diagnose(path: str, exc: BaseException | None = None, conn=None) -> dict:
    """A JSON-serialisable report: the code, the cause, the fix, the filesystem and the owner."""
    info = inspect_path(path)
    query_only_on = None
    if conn is not None:
        try:
            query_only_on = bool(conn.execute("PRAGMA query_only").fetchone()[0])
        except sqlite3.Error:
            query_only_on = None
    report = {"path": info["path"], "file_writable": info["writable"],
              "file_uid": info["uid"], "euid": info["euid"], "file_owner": info["owner"],
              "dir_writable": info["dir_writable"], "dir_uid": info["dir_uid"],
              "dir_owner": info["dir_owner"], "dir_readonly_mount": info.get("dir_readonly_mount"),
              "file_readonly_mount": info.get("file_readonly_mount"),
              "journal": info["header"],
              "wal": info["wal"], "shm": info["shm"], "wal_writable": info.get("wal_writable"),
              "shm_writable": info.get("shm_writable"), "query_only": query_only_on,
              "code": None, "name": None, "message": None, "class": None, "cause": None,
              "fix": None}
    if exc is not None:
        name = getattr(exc, "sqlite_errorname", None)
        report.update({"code": getattr(exc, "sqlite_errorcode", None), "name": name,
                       "message": str(exc), "class": classify(exc),
                       "cause": cause(exc, info, query_only_on),
                       "fix": fix_for(name, info) or "see the SQLite result-code table"})
    return report


def explain(exc: BaseException, path: str | None = None, conn=None, log=None) -> str:
    """One log line: code, name, message, cause and fix. Calls log(text) when given."""
    name = getattr(exc, "sqlite_errorname", "UNKNOWN")
    code = getattr(exc, "sqlite_errorcode", "-")
    text = "%s (%s)" % (name, code)
    info = None
    if path:
        info = inspect_path(path)
        query_only_on = None
        if conn is not None:
            try:
                query_only_on = bool(conn.execute("PRAGMA query_only").fetchone()[0])
            except sqlite3.Error:
                query_only_on = None
        text += " on %s: %s - %s" % (info["path"], exc, cause(exc, info, query_only_on))
    else:
        text += ": %s" % exc
    fix = fix_for(name, info)
    if fix:
        text += ". Fix: " + fix
    if log is not None:
        log(text)
    return text


def render(path: str, report: dict) -> str:
    """The plain-text preflight report the CLI prints."""
    info = report["info"]
    lines = ["path: %s" % info["path"],
             "header: %s  file mode: %s  dir: %s (%s)" % (
                 info["header"], oct(info["mode"] or 0)[2:], info["dir"],
                 oct(info["dir_mode"] or 0)[2:])]
    lines += ["check %s: %s - %s" % (check["name"], "ok" if check["ok"] else "FAIL",
                                      check["detail"]) for check in report["checks"]]
    if report["ok"]:
        lines.append("writable: yes")
    else:
        lines.append("writable: no (%s)" % ", ".join(report["problems"]))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """python3 sqlguard.py [--json] /path/to/app.db: exit 0 when a write can succeed."""
    args = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in args
    paths = [arg for arg in args if arg != "--json"]
    if not paths:
        print("usage: python3 sqlguard.py [--json] /path/to/app.db")
        return 2
    report = preflight(paths[0])
    print(json.dumps(report, indent=1) if as_json else render(paths[0], report))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
