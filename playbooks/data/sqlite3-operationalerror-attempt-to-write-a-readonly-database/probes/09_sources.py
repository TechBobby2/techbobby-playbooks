"""Verify every quotation (saved documentation pages and saved source lines) against its text.

    python3 probes/09_sources.py     # reads sources/ -> results/09_sources.json
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "09_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


QUOTES = [
    {"key": "rescode_readonly", "file": "rescode.txt", "start": 469, "end": 473,
     "page": "SQLite result codes — SQLITE_READONLY (8)",
     "must": "the current database connection does not have write permission"},
    {"key": "rescode_busy_recovery", "file": "rescode.txt", "start": 798, "end": 804,
     "page": "SQLite result codes — SQLITE_BUSY_RECOVERY (261)",
     "must": "because another process is busy recovering a WAL mode database file following a crash"},
    {"key": "rescode_recovery", "file": "rescode.txt", "start": 823, "end": 829,
     "page": "SQLite result codes — SQLITE_READONLY_RECOVERY (264)",
     "must": "needs to be recovered and recovery requires write access but only read access is available"},
    {"key": "rescode_cantlock", "file": "rescode.txt", "start": 963, "end": 968,
     "page": "SQLite result codes — SQLITE_READONLY_CANTLOCK (520)",
     "must": "the shared-memory file associated with that database is read-only"},
    {"key": "rescode_rollback", "file": "rescode.txt", "start": 1051, "end": 1056,
     "page": "SQLite result codes — SQLITE_READONLY_ROLLBACK (776)",
     "must": "it has a hot journal that needs to be rolled back but cannot because the database is readonly"},
    {"key": "rescode_dbmoved", "file": "rescode.txt", "start": 1102, "end": 1109,
     "page": "SQLite result codes — SQLITE_READONLY_DBMOVED (1032)",
     "must": "the database file has been moved since it was opened"},
    {"key": "rescode_cantinit", "file": "rescode.txt", "start": 1145, "end": 1154,
     "page": "SQLite result codes — SQLITE_READONLY_CANTINIT (1288)",
     "must": "the current process does not have write permission on the shared memory region"},
    {"key": "rescode_directory", "file": "rescode.txt", "start": 1193, "end": 1198,
     "page": "SQLite result codes — SQLITE_READONLY_DIRECTORY (1544)",
     "must": "does not have permission to create a journal file in the same directory"},
    {"key": "wal_readonly", "file": "wal.txt", "start": 510, "end": 526,
     "page": "SQLite — Write-Ahead Logging, 5. Read-Only Databases",
     "must": "The -shm and -wal files already exist and are readable"},
    {"key": "wal_file_keep", "file": "wal.txt", "start": 497, "end": 501,
     "page": "SQLite — Write-Ahead Logging, 4. The WAL File",
     "must": "If a database file is separated from its WAL file"},
    {"key": "corrupt_backup_safe", "file": "howtocorrupt.txt", "start": 236, "end": 256,
     "page": "SQLite — How To Corrupt An SQLite Database File, 1.2",
     "must": "The VACUUM INTO filename command copies out the current state of an SQLite "
             "database into a separate file"},
    {"key": "pydoc_backup", "file": "pysqlite.txt", "start": 1317, "end": 1319,
     "page": "Python 3.12 sqlite3 — sqlite3.Connection.backup()",
     "must": "Create a backup of an SQLite database"},
    {"key": "uri_mode_ro", "file": "uri.txt", "start": 141, "end": 142,
     "page": "SQLite — Uniform Resource Identifiers, section 1",
     "must": "the database can be opened read-only by using \"mode=ro\" as a query parameter"},
    {"key": "uri_immutable", "file": "uri.txt", "start": 313, "end": 323,
     "page": "SQLite — Uniform Resource Identifiers, immutable=1",
     "must": "it skips all file locking and change detection"},
    {"key": "pragma_query_only", "file": "pragma.txt", "start": 1659, "end": 1668,
     "page": "SQLite — PRAGMA query_only",
     "must": "any attempt to CREATE, DELETE, DROP, INSERT, or UPDATE will result in an SQLITE_READONLY error"},
    {"key": "pydoc_errorcode", "file": "pysqlite.txt", "start": 2039, "end": 2053,
     "page": "Python 3.12 sqlite3 — sqlite_errorcode and sqlite_errorname",
     "must": "The symbolic name of the numeric error code"},
    {"key": "pydoc_operational", "file": "pysqlite.txt", "start": 2087, "end": 2092,
     "page": "Python 3.12 sqlite3 — exception sqlite3.OperationalError",
     "must": "OperationalError is a subclass of DatabaseError"},
    {"key": "pydoc_uri_example", "file": "pysqlite.txt", "start": 2557, "end": 2573,
     "page": "Python 3.12 sqlite3 — How to work with SQLite URIs",
     "must": "OperationalError: attempt to write a readonly database"},
]

SOURCE_QUOTES = [
    {"key": "src_errstr", "file": "src/sqlite_main.c", "start": 1662, "end": 1665,
     "page": "SQLite 3.46.1, src/main.c, sqlite3ErrStr[]",
     "must": '/* SQLITE_READONLY    */ "attempt to write a readonly database",'},
    {"key": "src_cantinit", "file": "src/sqlite_os_unix.c", "start": 4601, "end": 4606,
     "page": "SQLite 3.46.1, src/os_unix.c, unixShmLock()",
     "must": "rc = SQLITE_READONLY_CANTINIT;"},
    {"key": "src_shm_readonly", "file": "src/sqlite_os_unix.c", "start": 4956, "end": 4963,
     "page": "SQLite 3.46.1, src/os_unix.c, unixShmMap()",
     "must": "if( pShmNode->isReadonly && rc==SQLITE_OK ) rc = SQLITE_READONLY;"},
    {"key": "src_readonly_directory", "file": "src/sqlite_os_unix.c", "start": 6395, "end": 6398,
     "page": "SQLite 3.46.1, src/os_unix.c, unixOpen()",
     "must": "rc = SQLITE_READONLY_DIRECTORY;"},
    {"key": "src_readonly_fallback", "file": "src/sqlite_os_unix.c", "start": 6400, "end": 6406,
     "page": "SQLite 3.46.1, src/os_unix.c, unixOpen()",
     "must": "Failed to open the file for read/write access. Try read-only."},
    {"key": "src_readonly_operr", "file": "src/cpython_sqlite_util.c", "start": 45, "end": 53,
     "page": "CPython 3.12.16, Modules/_sqlite/util.c, get_exception_class()",
     "must": "case SQLITE_READONLY:"},
    {"key": "src_pysqlite_code", "file": "src/cpython_sqlite_util.c", "start": 83, "end": 91,
     "page": "CPython 3.12.16, Modules/_sqlite/util.c, raise_exception()",
     "must": 'PyObject_SetAttrString(exc, "sqlite_errorcode", code)'},
    {"key": "src_pysqlite_name", "file": "src/cpython_sqlite_util.c", "start": 93, "end": 104,
     "page": "CPython 3.12.16, Modules/_sqlite/util.c, raise_exception()",
     "must": 'PyObject_SetAttrString(exc, "sqlite_errorname", name)'},
    {"key": "src_pysqlite_seterror", "file": "src/cpython_sqlite_util.c", "start": 121, "end": 136,
     "page": "CPython 3.12.16, Modules/_sqlite/util.c, _pysqlite_seterror()",
     "must": "raise_exception(exc_class, extended_errcode, errmsg);"},
    {"key": "src_header_codes", "file": "src/sqlite_h.in", "start": 548, "end": 552,
     "page": "SQLite 3.46.1, src/sqlite.h.in, extended result code constants",
     "must": "#define SQLITE_READONLY_CANTLOCK       (SQLITE_READONLY | (2<<8))"},
    {"key": "src_shm_readonly_open", "file": "src/sqlite_os_unix.c", "start": 4757, "end": 4769,
     "page": "SQLite 3.46.1, src/os_unix.c, unixOpenSharedMemory()",
     "must": "pShmNode->isReadonly = 1;"},
    {"key": "src_wal_cantinit_fallback", "file": "src/sqlite_wal.c", "start": 2643, "end": 2655,
     "page": "SQLite 3.46.1, src/wal.c, walIndexReadHdr()",
     "must": "pWal->exclusiveMode = WAL_HEAPMEMORY_MODE;"},
    {"key": "src_wal_recovery", "file": "src/sqlite_wal.c", "start": 2676, "end": 2681,
     "page": "SQLite 3.46.1, src/wal.c, walIndexReadHdr()",
     "must": "rc = SQLITE_READONLY_RECOVERY;"},
    {"key": "src_pager_hotjournal", "file": "src/sqlite_pager.c", "start": 5159, "end": 5177,
     "page": "SQLite 3.46.1, src/pager.c, hasHotJournal()",
     "must": "*pExists = (first!=0);"},
    {"key": "src_pager_journal_zero", "file": "src/sqlite_pager.c", "start": 1485, "end": 1492,
     "page": "SQLite 3.46.1, src/pager.c, writeJournalHdr()",
     "must": "memset(zHeader, 0, sizeof(aJournalMagic)+4);"},
    {"key": "src_pager_rollback", "file": "src/sqlite_pager.c", "start": 5259, "end": 5263,
     "page": "SQLite 3.46.1, src/pager.c, sqlite3PagerSharedLock()",
     "must": "rc = SQLITE_READONLY_ROLLBACK;"},
]


def verify_quotes(specs: list[dict], base: pathlib.Path) -> tuple[list[dict], list[str]]:
    records = []
    missing = []
    for spec in specs:
        path = base / spec["file"]
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
        slice_lines = lines[spec["start"] - 1:spec["end"]]
        slice_text = "\n".join(slice_lines)
        quote = norm(slice_text)
        whole = norm("\n".join(lines))
        ok = quote in whole and norm(spec["must"]) in quote
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": spec["start"], "line_end": spec["end"], "quote": quote,
            "must": spec["must"], "lines": [line.rstrip("\n") for line in slice_lines],
            "sha256": hashlib.sha256(slice_text.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def downloads_record() -> dict:
    files = []
    for path in sorted(SOURCES.rglob("*")):
        if path.is_file() and path.suffix in {".html", ".txt", ".c", ".in"} and path.name != "downloads.json":
            files.append({"name": str(path.relative_to(SOURCES)),
                          "bytes": path.stat().st_size,
                          "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    record = {"fetched_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
              "sources": [
                  {"name": "rescode", "url": "https://www.sqlite.org/rescode.html"},
                  {"name": "wal", "url": "https://www.sqlite.org/wal.html"},
                  {"name": "uri", "url": "https://www.sqlite.org/uri.html"},
                  {"name": "pragma", "url": "https://www.sqlite.org/pragma.html"},
                  {"name": "pysqlite", "url": "https://docs.python.org/3/library/sqlite3.html"},
                  {"name": "howtocorrupt", "url": "https://www.sqlite.org/howtocorrupt.html"},
                  {"name": "sqlite_src", "url": "https://github.com/sqlite/sqlite/tree/version-3.46.1/src"},
                  {"name": "cpython_src", "url": "https://github.com/python/cpython/tree/v3.12.16/Modules/_sqlite"},
              ],
              "files": files}
    (SOURCES / "downloads.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return record


def main() -> None:
    downloads = downloads_record()
    quotes, missing = verify_quotes(QUOTES, SOURCES)
    source_quotes, missing_source = verify_quotes(SOURCE_QUOTES, SOURCES)
    missing += missing_source
    verified = sum(1 for record in quotes + source_quotes if record["verified"])
    total = len(quotes) + len(source_quotes)
    payload = {"verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": total,
               "verified": verified, "missing": missing,
               "docs_total": len(quotes), "source_total": len(source_quotes),
               "quotes": quotes, "source_quotes": source_quotes, "downloads": downloads}
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"quotes verified: {verified}/{total} (docs {len(quotes)}, source {len(source_quotes)});"
          f" missing: {missing}")
    for record in quotes + source_quotes:
        print(f"  {record['key']:26} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']}-{record['line_end']} "
              f"{record['quote'][:90]}")


if __name__ == "__main__":
    main()
