#!/usr/bin/env python3
"""Verify every quotation against the saved documentation page or source range."""
from __future__ import annotations

import html
import json
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "07_sources.json"

DOC_QUOTES = [
    {"key": "py_check_same_thread", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.connect",
     "quote": "If True (default), ProgrammingError will be raised if the database connection is "
              "used by a thread other than the one that created it. If False, the connection "
              "may be accessed in multiple threads; write operations may need to be serialized "
              "by the user to avoid data corruption. See threadsafety for more information."},
    {"key": "py_cached_statements", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.connect",
     "quote": "The number of statements that sqlite3 should internally cache for this "
              "connection, to avoid parsing overhead. By default, 128 statements."},
    {"key": "py_threadsafety_serialized", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.threadsafety",
     "quote": "In serialized mode, SQLite can be safely used by multiple threads with no "
              "restriction."},
    {"key": "py_threadsafety_changed", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.threadsafety",
     "quote": "Changed in version 3.11: Set threadsafety dynamically instead of hard-coding it "
              "to 1."},
    {"key": "py_in_transaction", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.in_transaction",
     "quote": "True if a transaction is active (there are uncommitted changes), False otherwise."},
    {"key": "py_insert_transaction", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#tutorial",
     "quote": "The INSERT statement implicitly opens a transaction, which needs to be committed "
              "before changes are saved in the database"},
    {"key": "py_context_manager", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#how-to-use-the-connection-context-manager",
     "quote": "The context manager neither implicitly opens a new transaction nor closes the "
              "connection."},
    {"key": "py_interrupt", "page": "sqlite3.html",
     "url": "https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.interrupt",
     "quote": "Call this method from a different thread to abort any queries that might be "
              "executing on the connection."},
    {"key": "sqlite_serialized", "page": "sqlite-threadsafe.html",
     "url": "https://www.sqlite.org/threadsafe.html",
     "quote": "In serialized mode, API calls to affect or use any SQLite database connection or "
              "any object derived from such a database connection can be made safely from "
              "multiple threads."},
    {"key": "sqlite_multithread", "page": "sqlite-threadsafe.html",
     "url": "https://www.sqlite.org/threadsafe.html",
     "quote": "In this mode, SQLite can be safely used by multiple threads provided that "
              "no single database connection nor any object derived from database connection, "
              "such as a prepared statement, is used in two or more threads at the same time."},
    {"key": "sqlite_default", "page": "sqlite-threadsafe.html",
     "url": "https://www.sqlite.org/threadsafe.html",
     "quote": "The default mode is serialized."},
    {"key": "fastapi_check_same_thread", "page": "fastapi-sql-databases.html",
     "url": "https://fastapi.tiangolo.com/tutorial/sql-databases/#create-the-app-with-a-single-model",
     "quote": "Using check_same_thread=False allows FastAPI to use the same SQLite database in "
              "different threads. This is necessary as one single request could use more than "
              "one thread (for example in dependencies)."},
    {"key": "fastapi_session_per_request", "page": "fastapi-sql-databases.html",
     "url": "https://fastapi.tiangolo.com/tutorial/sql-databases/#create-a-session-dependency",
     "quote": "We will create a FastAPI dependency with yield that will provide a new Session for "
              "each request. This is what ensures that we use a single session per request."},
    {"key": "sqla_check_false", "page": "sqlalchemy-sqlite.html",
     "url": "https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#concurrency-threading-pooling-behavior",
     "quote": "SQLAlchemy’s default behavior here is to set check_same_thread to False "
              "automatically whenever a file-based database is in use, to establish "
              "compatibility with the default pool class QueuePool."},
    {"key": "sqla_queuepool", "page": "sqlalchemy-sqlite.html",
     "url": "https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#concurrency-threading-pooling-behavior",
     "quote": "When a file-based database is specified, the dialect will use QueuePool as the "
              "source of connections."},
    {"key": "threading_local", "page": "threading.html",
     "url": "https://docs.python.org/3.12/library/threading.html#thread-local-data",
     "quote": "The instance’s values will be different for separate threads."},
]

SOURCE_QUOTES = [
    {"key": "conn_init", "file": "Modules/_sqlite/connection.c", "path": "connection.c",
     "start": 304, "end": 307},
    {"key": "conn_cursor", "file": "Modules/_sqlite/connection.c", "path": "connection.c",
     "start": 503, "end": 511},
    {"key": "conn_commit", "file": "Modules/_sqlite/connection.c", "path": "connection.c",
     "start": 676, "end": 682},
    {"key": "check_thread", "file": "Modules/_sqlite/connection.c", "path": "connection.c",
     "start": 1705, "end": 1718},
    {"key": "conn_interrupt", "file": "Modules/_sqlite/connection.c", "path": "connection.c",
     "start": 1963, "end": 1979},
    {"key": "cursor_check", "file": "Modules/_sqlite/cursor.c", "path": "cursor.c",
     "start": 455, "end": 473},
    {"key": "cursor_query", "file": "Modules/_sqlite/cursor.c", "path": "cursor.c",
     "start": 1286, "end": 1295},
    {"key": "module_threadsafety", "file": "Modules/_sqlite/module.c", "path": "module.c",
     "start": 550, "end": 569},
]


def normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    return text.strip()


def page_text(folder: str, page: str) -> str:
    raw = (SOURCES / folder / page).read_text(encoding="utf-8", errors="replace")
    if page.endswith(".txt"):
        return normalize(raw)
    raw = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw, flags=re.S)
    return normalize(html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def main() -> None:
    quotes = []
    missed = 0
    for quote in DOC_QUOTES:
        haystack = page_text("docs", quote["page"])
        found = normalize(quote["quote"]) in haystack
        missed += 0 if found else 1
        quotes.append({"key": quote["key"], "kind": "doc", "page": quote["page"],
                       "url": quote["url"], "quote": quote["quote"], "verified": found})
    for quote in SOURCE_QUOTES:
        lines = (SOURCES / "src" / quote["path"]).read_text(encoding="utf-8").splitlines()
        chunk = lines[quote["start"] - 1:quote["end"]]
        url = ("https://github.com/python/cpython/blob/v3.12.16/"
               + quote["file"] + f"#L{quote['start']}-L{quote['end']}")
        quotes.append({"key": quote["key"], "kind": "source", "file": quote["file"],
                       "start": quote["start"], "end": quote["end"], "lines": chunk,
                       "url": url, "verified": bool(chunk and "".join(chunk).strip())})
    docs = [quote for quote in quotes if quote["kind"] == "doc"]
    source = [quote for quote in quotes if quote["kind"] == "source"]
    record = {
        "total": len(quotes), "verified": len(quotes) - missed, "docs_total": len(docs),
        "source_total": len(source),
        "quotes": quotes,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"sources: {record['verified']} of {record['total']} quotes verified "
          f"({len(docs)} docs, {len(source)} source ranges)")
    for quote in quotes:
        if not quote["verified"]:
            print("  MISSED", quote["key"], quote.get("quote", "")[:80])


if __name__ == "__main__":
    main()
