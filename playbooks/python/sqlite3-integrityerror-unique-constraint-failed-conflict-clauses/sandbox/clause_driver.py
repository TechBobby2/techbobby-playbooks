#!/usr/bin/env python3
"""Run one conflict-clause case in a fresh interpreter and print the outcome as JSON."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile

DDL = """
CREATE TABLE t(id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE, name TEXT);
CREATE TABLE audit(op TEXT, email TEXT);
CREATE TRIGGER t_del AFTER DELETE ON t
BEGIN INSERT INTO audit VALUES ('delete', old.email); END;
CREATE TRIGGER t_ins AFTER INSERT ON t
BEGIN INSERT INTO audit VALUES ('insert', new.email); END;
CREATE TRIGGER t_upd AFTER UPDATE ON t
BEGIN INSERT INTO audit VALUES ('update', new.email); END;
"""

SINGLE = {
    "default_abort": "INSERT INTO t(email, name) VALUES ('a@x', 'New')",
    "abort": "INSERT OR ABORT INTO t(email, name) VALUES ('a@x', 'New')",
    "rollback": "INSERT OR ROLLBACK INTO t(email, name) VALUES ('a@x', 'New')",
    "fail": "INSERT OR FAIL INTO t(email, name) VALUES ('a@x', 'New')",
    "ignore": "INSERT OR IGNORE INTO t(email, name) VALUES ('a@x', 'New')",
    "replace": "INSERT OR REPLACE INTO t(email, name) VALUES ('a@x', 'New')",
    "upsert_update": "INSERT INTO t(email, name) VALUES ('a@x', 'New') "
                     "ON CONFLICT(email) DO UPDATE SET name = excluded.name",
    "upsert_nothing": "INSERT INTO t(email, name) VALUES ('a@x', 'New') "
                      "ON CONFLICT(email) DO NOTHING",
}

MULTI = {
    "default_abort": "INSERT INTO t(email, name) VALUES "
                     "('ok1@x', '1'), ('a@x', '2'), ('ok3@x', '3')",
    "abort": "INSERT OR ABORT INTO t(email, name) VALUES "
             "('ok1@x', '1'), ('a@x', '2'), ('ok3@x', '3')",
    "rollback": "INSERT OR ROLLBACK INTO t(email, name) VALUES "
                "('ok1@x', '1'), ('a@x', '2'), ('ok3@x', '3')",
    "fail": "INSERT OR FAIL INTO t(email, name) VALUES "
            "('ok1@x', '1'), ('a@x', '2'), ('ok3@x', '3')",
    "ignore": "INSERT OR IGNORE INTO t(email, name) VALUES "
              "('ok1@x', '1'), ('a@x', '2'), ('ok3@x', '3')",
    "replace": "INSERT OR REPLACE INTO t(email, name) VALUES "
               "('ok1@x', '1'), ('a@x', '2'), ('ok3@x', '3')",
    "upsert_update": "INSERT INTO t(email, name) VALUES ('ok1@x', '1'), ('a@x', '2'), "
                     "('ok3@x', '3') ON CONFLICT(email) DO UPDATE SET name = excluded.name",
    "upsert_nothing": "INSERT INTO t(email, name) VALUES ('ok1@x', '1'), ('a@x', '2'), "
                      "('ok3@x', '3') ON CONFLICT(email) DO NOTHING",
}


def fresh() -> tuple[sqlite3.Connection, str, str]:
    workdir = tempfile.mkdtemp(prefix="clause-")
    path = os.path.join(workdir, "case.db")
    con = sqlite3.connect(path, isolation_level=None)
    con.executescript(DDL)
    con.execute("INSERT INTO t(email, name) VALUES ('a@x', 'Ada')")
    con.execute("DELETE FROM audit")
    return con, path, workdir


def main() -> int:
    clause = sys.argv[1]
    record: dict = {"clause": clause}
    con, path, workdir = fresh()
    excepted = None
    rowcount = None
    try:
        cur = con.execute(SINGLE[clause])
        rowcount = cur.rowcount
    except sqlite3.Error as exc:                                   # noqa: BLE001
        excepted = {"type": type(exc).__name__, "message": str(exc),
                    "name": getattr(exc, "sqlite_errorname", None)}
    record.update({
        "raised": excepted is not None,
        "type": excepted["type"] if excepted else None,
        "message": excepted["message"] if excepted else None,
        "errorname": excepted["name"] if excepted else None,
        "rowcount": rowcount,
        "rows_after": con.execute("SELECT count(*) FROM t").fetchone()[0],
        "id_after": con.execute("SELECT id FROM t WHERE email = 'a@x'").fetchone()[0],
        "name_after": con.execute("SELECT name FROM t WHERE email = 'a@x'").fetchone()[0],
        "audit": [list(row) for row in con.execute("SELECT op, email FROM audit ORDER BY rowid")],
        "lastrowid": con.execute("SELECT last_insert_rowid()").fetchone()[0],
        "changes": con.execute("SELECT changes()").fetchone()[0],
        "in_transaction": con.in_transaction,
    })
    con.close()
    os.remove(path)
    os.rmdir(workdir)

    con, path, workdir = fresh()
    multi_exc = None
    try:
        con.execute(MULTI[clause])
    except sqlite3.Error as exc:                                   # noqa: BLE001
        multi_exc = str(exc)
    record["multi_error"] = multi_exc
    record["multi_emails"] = [row[0] for row in
                              con.execute("SELECT email FROM t ORDER BY email")]
    con.close()
    os.remove(path)
    os.rmdir(workdir)

    # An explicit transaction shows which clauses end the transaction.
    con, path, workdir = fresh()
    con.execute("BEGIN")
    tx_exc = None
    try:
        con.execute(SINGLE[clause])
    except sqlite3.Error as exc:                                   # noqa: BLE001
        tx_exc = str(exc)
    record["tx_in_transaction_after"] = con.in_transaction
    record["tx_after"] = [list(row) for row in
                          con.execute("SELECT email, name FROM t ORDER BY email")]
    record["tx_error"] = tx_exc
    if con.in_transaction:
        con.execute("ROLLBACK")
    con.close()
    os.remove(path)
    os.rmdir(workdir)

    # REPLACE with recursive triggers on: the delete trigger fires.
    if clause == "replace":
        con, path, workdir = fresh()
        con.execute("PRAGMA recursive_triggers = ON")
        con.execute("DELETE FROM audit")
        con.execute(SINGLE[clause])
        record["recursive_audit"] = [list(row) for row in
                                     con.execute("SELECT op, email FROM audit ORDER BY rowid")]
        con.close()
        os.remove(path)
        os.rmdir(workdir)

    print(json.dumps(record, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
