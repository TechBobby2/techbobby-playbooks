#!/usr/bin/env python3
"""Verify every quoted documentation passage and source line range against the saved files."""
from __future__ import annotations

import html
import json
import pathlib
import re
import unicodedata

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
DOCS = ROOT / "sources" / "docs"
SRC = ROOT / "sources" / "src"
OUT = ROOT / "results" / "07_sources.json"

DOC_QUOTES = [
    {"key": "integrity_error", "file": "sqlite3.html",
     "page": "Python 3.12 docs, sqlite3 exceptions",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.IntegrityError",
     "must": "Exception raised when the relational integrity of the database is affected, "
             "e.g. a foreign key check fails."},
    {"key": "err_code", "file": "sqlite3.html",
     "page": "Python 3.12 docs, sqlite3 exception attributes",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Error.sqlite_errorcode",
     "must": "The numeric error code from the SQLite API"},
    {"key": "err_name", "file": "sqlite3.html",
     "page": "Python 3.12 docs, sqlite3 exception attributes",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Error.sqlite_errorname",
     "must": "The symbolic name of the numeric error code from the SQLite API"},
    {"key": "timeout", "file": "sqlite3.html",
     "page": "Python 3.12 docs, sqlite3.connect timeout",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.connect",
     "must": "How many seconds the connection should wait before raising an OperationalError "
             "when a table is locked."},
    {"key": "upsert_desc", "file": "lang_upsert.html",
     "page": "SQLite docs, UPSERT",
     "url": "https://www.sqlite.org/lang_upsert.html",
     "must": "UPSERT is a clause added to INSERT that causes the INSERT to behave as an "
             "UPDATE or a no-op if the INSERT would violate a uniqueness constraint."},
    {"key": "upsert_only_unique", "file": "lang_upsert.html",
     "page": "SQLite docs, UPSERT",
     "url": "https://www.sqlite.org/lang_upsert.html",
     "must": "The UPSERT processing happens only for uniqueness constraints."},
    {"key": "excluded", "file": "lang_upsert.html",
     "page": "SQLite docs, UPSERT",
     "url": "https://www.sqlite.org/lang_upsert.html",
     "must": "To use the value that would have been inserted had the constraint not failed, "
             "add the special \"excluded.\" table qualifier to the column name."},
    {"key": "conflict_allowed", "file": "lang_conflict.html",
     "page": "SQLite docs, ON CONFLICT",
     "url": "https://www.sqlite.org/lang_conflict.html",
     "must": "The ON CONFLICT clause is allowed on UNIQUE, NOT NULL, and PRIMARY KEY "
             "constraints only."},
    {"key": "abort_desc", "file": "lang_conflict.html",
     "page": "SQLite docs, ON CONFLICT",
     "url": "https://www.sqlite.org/lang_conflict.html",
     "must": "the ABORT resolution algorithm aborts the current SQL statement with an "
             "SQLITE_CONSTRAINT error and backs out any changes made by the current SQL "
             "statement; but changes caused by prior SQL statements within the same "
             "transaction are preserved and the transaction remains active."},
    {"key": "fail_desc", "file": "lang_conflict.html",
     "page": "SQLite docs, ON CONFLICT",
     "url": "https://www.sqlite.org/lang_conflict.html",
     "must": "The FAIL behavior only works for uniqueness, NOT NULL, and CHECK constraints. "
             "A foreign key constraint violation causes an ABORT."},
    {"key": "ignore_foreign", "file": "lang_conflict.html",
     "page": "SQLite docs, ON CONFLICT",
     "url": "https://www.sqlite.org/lang_conflict.html",
     "must": "However, the IGNORE conflict resolution algorithm works like ABORT for "
             "foreign key constraint errors."},
    {"key": "replace_triggers", "file": "lang_conflict.html",
     "page": "SQLite docs, ON CONFLICT",
     "url": "https://www.sqlite.org/lang_conflict.html",
     "must": "When the REPLACE conflict resolution strategy deletes rows in order to satisfy "
             "a constraint, delete triggers fire if and only if recursive triggers are "
             "enabled."},
    {"key": "raise_trigger", "file": "lang_createtrigger.html",
     "page": "SQLite docs, CREATE TRIGGER (RAISE)",
     "url": "https://www.sqlite.org/lang_createtrigger.html",
     "must": "An error code of SQLITE_CONSTRAINT is returned to the application, along with "
             "the specified error message."},
    {"key": "fk_default", "file": "foreignkeys.html",
     "page": "SQLite docs, Foreign Key Support",
     "url": "https://www.sqlite.org/foreignkeys.html",
     "must": "Foreign key constraints are disabled by default (for backwards compatibility), "
             "so must be enabled separately for each database connection."},
    {"key": "rescode_unique", "file": "rescode.html",
     "page": "SQLite docs, Result Codes",
     "url": "https://www.sqlite.org/rescode.html#constraint_unique",
     "must": "The SQLITE_CONSTRAINT_UNIQUE error code is an extended error code for "
             "SQLITE_CONSTRAINT indicating that a UNIQUE constraint failed."},
]

SOURCE_QUOTES = [
    {"key": "util_class", "file": "Modules__sqlite_util.c", "start": 58, "end": 60,
     "must": "return state->IntegrityError;"},
    {"key": "util_setattr", "file": "Modules__sqlite_util.c", "start": 87, "end": 87,
     "must": "PyObject_SetAttrString(exc, \"sqlite_errorcode\", code)"},
    {"key": "util_extended", "file": "Modules__sqlite_util.c", "start": 131, "end": 135,
     "must": "int extended_errcode = sqlite3_extended_errcode(db);"},
    {"key": "cursor_rowcount", "file": "Modules__sqlite_cursor.c", "start": 942, "end": 946,
     "must": "self->rowcount += (long)sqlite3_changes(self->connection->db);"},
]

GITHUB = "https://github.com/python/cpython/blob"
SOURCE_URLS = {
    "Modules__sqlite_util.c": GITHUB + "/v3.12.16/Modules/_sqlite/util.c",
    "Modules__sqlite_cursor.c": GITHUB + "/v3.12.16/Modules/_sqlite/cursor.c",
    "Modules__sqlite_connection.c": GITHUB + "/v3.12.16/Modules/_sqlite/connection.c",
}


def page_text(path: pathlib.Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S)
    raw = re.sub(r"<[^>]+>", " ", raw)
    text = unicodedata.normalize("NFKC", html.unescape(raw))
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return " ".join(text.split())


def main() -> int:
    quotes = []
    for spec in DOC_QUOTES:
        text = page_text(DOCS / spec["file"])
        needle = spec["must"].replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
        needle = re.sub(r"\s+([,.;:])", r"\1", needle)
        ok = needle in text
        quotes.append({"kind": "doc", "key": spec["key"], "file": spec["file"],
                       "page": spec["page"], "url": spec["url"], "quote": spec["must"],
                       "verified": ok})
        print(("OK  " if ok else "MISS"), "doc", spec["key"])
    for spec in SOURCE_QUOTES:
        lines = (SRC / spec["file"]).read_text(encoding="utf-8").splitlines()
        chunk = lines[spec["start"] - 1:spec["end"]]
        joined = "\n".join(line.rstrip() for line in chunk)
        ok = spec["must"] in joined
        quotes.append({"kind": "source", "key": spec["key"], "file": spec["file"],
                       "start": spec["start"], "end": spec["end"], "lines": chunk,
                       "url": f"{SOURCE_URLS[spec['file']]}#L{spec['start']}-L{spec['end']}",
                       "quote": joined, "verified": ok})
        print(("OK  " if ok else "MISS"), "src", spec["key"])
    total = len(quotes)
    verified = sum(1 for quote in quotes if quote["verified"])
    record = {"total": total, "verified": verified,
              "docs_total": len(DOC_QUOTES), "source_total": len(SOURCE_QUOTES),
              "quotes": quotes}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{verified} of {total} verified verbatim ({len(DOC_QUOTES)} docs, "
          f"{len(SOURCE_QUOTES)} source ranges)")
    return 0 if verified == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
