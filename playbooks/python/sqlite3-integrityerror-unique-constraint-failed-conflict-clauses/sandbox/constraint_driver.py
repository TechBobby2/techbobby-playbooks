#!/usr/bin/env python3
"""Run one constraint case in a fresh interpreter and print the outcome as JSON."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile

CASES = {
    "pk_integer": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)",
        "setup": ["INSERT INTO t(id, v) VALUES (1, 'a')"],
        "sql": "INSERT INTO t(id, v) VALUES (1, 'b')",
    },
    "pk_text": {
        "ddl": "CREATE TABLE t(id TEXT PRIMARY KEY, v TEXT)",
        "setup": ["INSERT INTO t(id, v) VALUES ('k', 'a')"],
        "sql": "INSERT INTO t(id, v) VALUES ('k', 'b')",
    },
    "unique_col": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT)",
        "setup": ["INSERT INTO t(email, name) VALUES ('a@x', 'A')"],
        "sql": "INSERT INTO t(email, name) VALUES ('a@x', 'B')",
    },
    "unique_composite": {
        "ddl": "CREATE TABLE t(a TEXT, b TEXT, v TEXT, UNIQUE(a, b))",
        "setup": ["INSERT INTO t VALUES ('x', 'y', '1')"],
        "sql": "INSERT INTO t VALUES ('x', 'y', '2')",
    },
    "unique_null": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT UNIQUE)",
        "setup": ["INSERT INTO t(email) VALUES (NULL)"],
        "sql": "INSERT INTO t(email) VALUES (NULL)",
    },
    "unique_null_composite": {
        "ddl": "CREATE TABLE t(a TEXT, b TEXT, UNIQUE(a, b))",
        "setup": ["INSERT INTO t VALUES ('x', NULL)"],
        "sql": "INSERT INTO t VALUES ('x', NULL)",
    },
    "unique_binary": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT UNIQUE)",
        "setup": ["INSERT INTO t(email) VALUES ('Ada@x')"],
        "sql": "INSERT INTO t(email) VALUES ('ada@x')",
    },
    "collate_nocase": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT UNIQUE COLLATE NOCASE)",
        "setup": ["INSERT INTO t(email) VALUES ('Ada@x')"],
        "sql": "INSERT INTO t(email) VALUES ('ada@x')",
    },
    "partial_unique": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT, active INTEGER);"
               " CREATE UNIQUE INDEX ux ON t(email) WHERE active = 1",
        "setup": ["INSERT INTO t(email, active) VALUES ('a@x', 1)"],
        "sql": "INSERT INTO t(email, active) VALUES ('a@x', 1)",
    },
    "partial_inactive": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT, active INTEGER);"
               " CREATE UNIQUE INDEX ux ON t(email) WHERE active = 1",
        "setup": ["INSERT INTO t(email, active) VALUES ('a@x', 1)"],
        "sql": "INSERT INTO t(email, active) VALUES ('a@x', 0)",
    },
    "expr_index": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT);"
               " CREATE UNIQUE INDEX ux ON t(lower(email))",
        "setup": ["INSERT INTO t(email) VALUES ('Ada@x')"],
        "sql": "INSERT INTO t(email) VALUES ('ada@x')",
    },
    "not_null": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, name TEXT NOT NULL)",
        "setup": ["INSERT INTO t(name) VALUES ('a')"],
        "sql": "INSERT INTO t(name) VALUES (NULL)",
    },
    "check": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, age INTEGER CHECK(age >= 0))",
        "setup": ["INSERT INTO t(age) VALUES (1)"],
        "sql": "INSERT INTO t(age) VALUES (-1)",
    },
    "foreign_key": {
        "ddl": "CREATE TABLE p(id INTEGER PRIMARY KEY);"
               " CREATE TABLE t(id INTEGER PRIMARY KEY, pid INTEGER REFERENCES p(id))",
        "setup": ["INSERT INTO p(id) VALUES (1)"],
        "sql": "INSERT INTO t(pid) VALUES (99)",
        "pragmas": ["PRAGMA foreign_keys = ON"],
    },
    "without_rowid": {
        "ddl": "CREATE TABLE t(a TEXT, b TEXT, PRIMARY KEY(a, b)) WITHOUT ROWID",
        "setup": ["INSERT INTO t VALUES ('x', 'y')"],
        "sql": "INSERT INTO t VALUES ('x', 'y')",
    },
    "trigger_raise": {
        "ddl": "CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT);"
               " CREATE TRIGGER tr BEFORE INSERT ON t WHEN new.v = 'bad'"
               " BEGIN SELECT RAISE(ABORT, 'value rejected by tr'); END",
        "setup": [],
        "sql": "INSERT INTO t(v) VALUES ('bad')",
    },
}


def main() -> int:
    case = sys.argv[1]
    spec = CASES[case]
    workdir = tempfile.mkdtemp(prefix="constraint-")
    path = os.path.join(workdir, "case.db")
    con = sqlite3.connect(path, isolation_level=None)
    for pragma in spec.get("pragmas", []):
        con.execute(pragma)
    con.executescript(spec["ddl"])
    for statement in spec["setup"]:
        con.execute(statement)
    record = {"case": case, "raised": False, "type": None, "message": None,
              "code": None, "name": None, "rowcount": None, "rows_after": None}
    try:
        cur = con.execute(spec["sql"])
        record["rowcount"] = cur.rowcount
    except sqlite3.Error as exc:                                   # noqa: BLE001
        record.update({"raised": True, "type": type(exc).__name__, "message": str(exc),
                       "code": getattr(exc, "sqlite_errorcode", None),
                       "name": getattr(exc, "sqlite_errorname", None)})
    record["rows_after"] = con.execute("SELECT count(*) FROM t").fetchone()[0]
    con.close()
    os.remove(path)
    os.rmdir(workdir)
    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
