"""Verify every quotation against the saved documentation pages and source files.

    python3 probes/06_sources.py    # reads sources/ -> results/06_sources.json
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
OUT = ROOT / "results" / "06_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_asyncpg_pool", "file": "asyncpg_usage.txt",
     "page": "asyncpg 0.32 usage — Connection Pools",
     "must": "For server-type type applications, that handle frequent requests and need the "
             "database connection for a short period time while handling a request, the use of a "
             "connection pool is recommended."},
    {"key": "doc_asyncpg_borrow", "file": "asyncpg_usage.txt",
     "page": "asyncpg 0.32 usage — Connection Pools",
     "must": "The resulting Pool object can then be used to borrow connections from the pool."},
    {"key": "doc_asyncpg_create", "file": "asyncpg_usage.txt",
     "page": "asyncpg 0.32 usage — Connection Pools",
     "must": "To create a connection pool, use the asyncpg.create_pool() function."},
    {"key": "doc_pg_cancel_new_connection", "file": "pg16_protocol_flow.txt",
     "page": "PostgreSQL 16 — 55.2.8 Canceling Requests in Progress",
     "must": "The cancel request is not sent directly on the open connection to the backend for "
             "reasons of implementation efficiency"},
    {"key": "doc_pg_cancel_wait", "file": "pg16_protocol_flow.txt",
     "page": "PostgreSQL 16 — 55.2.8 Canceling Requests in Progress",
     "must": "the frontend has no direct way to tell whether a cancel request has succeeded. It "
             "must continue to wait for the backend to respond to the query."},
    {"key": "doc_pg_pipeline", "file": "pg16_protocol_flow.txt",
     "page": "PostgreSQL 16 — 55.2.4 Pipelining",
     "must": "Use of the extended query protocol allows pipelining , which means sending a series "
             "of queries without waiting for earlier ones to complete."},
    {"key": "doc_asyncio_cancel", "file": "asyncio_task.txt",
     "page": "Python 3.12 asyncio — Task cancellation",
     "must": "A task is cancelled by calling Task.cancel() . The call does not stop the task, it "
             "only requests the cancellation."},
    {"key": "doc_asyncio_wait", "file": "asyncio_task.txt",
     "page": "Python 3.12 asyncio — Waiting for a cancelled task",
     "must": "After cancelling a task, it is often necessary to wait until it has finished "
             "cleaning up. Awaiting on the task raises asyncio.CancelledError , which has to be "
             "caught."},
]

SOURCE_QUOTES = [
    {"key": "src_atomic", "file": "src/asyncpg_connection.py", "start": 2696, "end": 2709,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, _Atomic",
     "must": "cannot perform operation: another operation is in progress"},
    {"key": "src_section_init", "file": "src/asyncpg_connection.py", "start": 116, "end": 118,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection.__init__",
     "must": "self._stmt_exclusive_section = _Atomic()"},
    {"key": "src_execute_guard", "file": "src/asyncpg_connection.py", "start": 1903, "end": 1913,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection._execute()",
     "must": "with self._stmt_exclusive_section:"},
    {"key": "src_executemany_guard", "file": "src/asyncpg_connection.py", "start": 2028, "end": 2034,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection._executemany()",
     "must": "with self._stmt_exclusive_section:"},
    {"key": "src_check_open", "file": "src/asyncpg_connection.py", "start": 1629, "end": 1631,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection._check_open()",
     "must": "raise exceptions.InterfaceError('connection is closed')"},
    {"key": "src_reset_query", "file": "src/asyncpg_connection.py", "start": 1777, "end": 1790,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection.get_reset_query()",
     "must": "SELECT pg_advisory_unlock_all();"},
    {"key": "src_proxy_released", "file": "src/asyncpg_pool.py", "start": 80, "end": 86,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, PoolConnectionProxy wrapper",
     "must": "connection has been released back to the pool"},
    {"key": "src_invalid_release", "file": "src/asyncpg_pool.py", "start": 1032, "end": 1037,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, Pool.release()",
     "must": "Pool.release() received invalid connection: "},
    {"key": "src_pool_defaults", "file": "src/asyncpg_pool.py", "start": 1201, "end": 1207,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, create_pool signature",
     "must": "min_size=10,"},
    {"key": "src_pool_docstring", "file": "src/asyncpg_pool.py", "start": 1346, "end": 1352,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, Pool docstring",
     "must": "An :exc:`~asyncpg.exceptions.InterfaceError` will be raised on any"},
    {"key": "src_pool_closed", "file": "src/asyncpg_pool.py", "start": 492, "end": 493,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, Pool._check_init()",
     "must": "raise exceptions.InterfaceError('pool is closed')"},
    {"key": "src_pool_closing", "file": "src/asyncpg_pool.py", "start": 1009, "end": 1011,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, Pool._acquire()",
     "must": "raise exceptions.InterfaceError('pool is closing')"},
    {"key": "src_pool_initializing", "file": "src/asyncpg_pool.py", "start": 489, "end": 491,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, Pool._async__init__()",
     "must": "'pool is being initialized in another task'"},
    {"key": "src_connresource_closed", "file": "src/asyncpg_connresource.py", "start": 40, "end": 44,
     "page": "asyncpg 0.32.0, asyncpg/connresource.py, ConnectionResource",
     "must": "the underlying connection is closed"},
    {"key": "src_interface_error_class", "file": "src/asyncpg_exceptions__base.py",
     "start": 208, "end": 213,
     "page": "asyncpg 0.32.0, asyncpg/exceptions/_base.py, InterfaceError",
     "must": "An error caused by improper use of asyncpg API."},
    {"key": "src_postgres_error_class", "file": "src/asyncpg_exceptions__base.py",
     "start": 165, "end": 166,
     "page": "asyncpg 0.32.0, asyncpg/exceptions/_base.py, PostgresError",
     "must": "Base class for all Postgres errors."},
    {"key": "src_in_failed_tx", "file": "src/asyncpg_exceptions___init__.py",
     "start": 484, "end": 485,
     "page": "asyncpg 0.32.0, asyncpg/exceptions/__init__.py, InFailedSQLTransactionError",
     "must": "sqlstate = '25P02'"},
    {"key": "src_conn_does_not_exist", "file": "src/asyncpg_exceptions___init__.py",
     "start": 56, "end": 57,
     "page": "asyncpg 0.32.0, asyncpg/exceptions/__init__.py, ConnectionDoesNotExistError",
     "must": "sqlstate = '08003'"},
    {"key": "src_cursor_transaction", "file": "src/asyncpg_cursor.py", "start": 114, "end": 117,
     "page": "asyncpg 0.32.0, asyncpg/cursor.py, BaseCursor._check_ready()",
     "must": "cursor cannot be created outside of a transaction"},
    {"key": "src_check_state", "file": "src/asyncpg_protocol.pyx", "start": 729, "end": 738,
     "page": "asyncpg 0.32.0, asyncpg/protocol/protocol.pyx, BaseProtocol._check_state()",
     "must": "cannot perform operation: another operation is in progress"},
    {"key": "src_protocol_query", "file": "src/asyncpg_protocol.pyx", "start": 326, "end": 341,
     "page": "asyncpg 0.32.0, asyncpg/protocol/protocol.pyx, BaseProtocol.query()",
     "must": "timeout = await self._wait_for_cancellation(timeout)"},
    {"key": "src_protocol_prepare", "file": "src/asyncpg_protocol.pyx", "start": 139, "end": 149,
     "page": "asyncpg 0.32.0, asyncpg/protocol/protocol.pyx, BaseProtocol.prepare()",
     "must": "self._check_state()"},
    {"key": "src_protocol_wait_cancel", "file": "src/asyncpg_protocol.pyx", "start": 746, "end": 757,
     "page": "asyncpg 0.32.0, asyncpg/protocol/protocol.pyx, BaseProtocol._wait_for_cancellation()",
     "must": "await asyncio.shield(self.cancel_waiter)"},
    {"key": "src_protocol_on_waiter", "file": "src/asyncpg_protocol.pyx", "start": 652, "end": 659,
     "page": "asyncpg 0.32.0, asyncpg/protocol/protocol.pyx, BaseProtocol._on_waiter_completed()",
     "must": "if fut.cancelled():"},
    {"key": "src_execute_noargs", "file": "src/asyncpg_connection.py", "start": 370, "end": 378,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection.execute() without arguments",
     "must": "result = await self._protocol.query(query, timeout)"},
    {"key": "src_conn_reset", "file": "src/asyncpg_connection.py", "start": 1590, "end": 1594,
     "page": "asyncpg 0.32.0, asyncpg/connection.py, Connection.reset()",
     "must": "await self.execute(reset_query)"},
    {"key": "src_pool_release_reset", "file": "src/asyncpg_pool.py", "start": 269, "end": 285,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, PoolConnectionHolder.release()",
     "must": "await self._con.reset(timeout=budget)"},
    {"key": "src_transaction_begin", "file": "src/asyncpg_transaction.py", "start": 145, "end": 151,
     "page": "asyncpg 0.32.0, asyncpg/transaction.py, Transaction.start()",
     "must": "await self._connection.execute(query)"},
    {"key": "src_cursor_bind_exec", "file": "src/asyncpg_cursor.py", "start": 118, "end": 131,
     "page": "asyncpg 0.32.0, asyncpg/cursor.py, BaseCursor._bind_exec()",
     "must": "await protocol.bind_execute("},
    {"key": "src_proxy_slots", "file": "src/asyncpg_pool.py", "start": 96, "end": 100,
     "page": "asyncpg 0.32.0, asyncpg/pool.py, PoolConnectionProxy __slots__",
     "must": "__slots__ = ('_con', '_holder')"},
]


def verify_docs() -> tuple[list[dict], list[str]]:
    records, missing = [], []
    for spec in DOC_QUOTES:
        path = SOURCES / spec["file"]
        text = norm(path.read_text(encoding="utf-8"))
        quote = norm(spec["must"])
        ok = quote in text
        if not ok:
            missing.append(spec["key"])
        records.append({
            "key": spec["key"], "page": spec["page"], "file": spec["file"],
            "line_start": None, "line_end": None, "quote": quote,
            "must": spec["must"], "lines": [quote],
            "sha256": hashlib.sha256(quote.encode()).hexdigest(),
            "file_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "verified": ok,
        })
    return records, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    records, missing = [], []
    for spec in SOURCE_QUOTES:
        path = SOURCES / spec["file"]
        lines = path.read_text(encoding="utf-8").split("\n")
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


def main() -> None:
    downloads_path = SOURCES / "downloads.json"
    downloads = json.loads(downloads_path.read_text(encoding="utf-8")) if downloads_path.exists() else {}
    quotes, missing = verify_docs()
    source_quotes, missing_source = verify_sources()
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
        print(f"  {record['key']:30} {'ok' if record['verified'] else 'MISSING'} "
              f"{record['file'].split('/')[-1]}:{record['line_start']} {record['quote'][:70]}")


if __name__ == "__main__":
    main()
