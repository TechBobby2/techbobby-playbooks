#!/usr/bin/env python3
"""Key-column NULLs and the duplicate check before a UNIQUE index, one case per interpreter."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile


def fresh(ddl: str) -> tuple[sqlite3.Connection, str, str]:
    work = tempfile.mkdtemp(prefix="quirk-")
    path = os.path.join(work, "q.db")
    con = sqlite3.connect(path)
    con.executescript(ddl)
    return con, path, work


def close(con: sqlite3.Connection, path: str, work: str) -> None:
    con.close()
    os.remove(path)
    os.rmdir(work)


SEED = ("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT, name TEXT);"
        " INSERT INTO users (email, name) VALUES"
        " ('a@x', 'Ada'), ('a@x', 'Ada L.'), ('b@x', 'Grace'), (NULL, 'N1'), (NULL, 'N2');")
PRECHECK = "SELECT email, COUNT(*) FROM users GROUP BY email HAVING COUNT(*) > 1"


def run(case: str) -> dict:
    out: dict = {"case": case}
    if case in ("text_pk_nulls", "text_pk_not_null", "without_rowid_pk_nulls"):
        ddl = {"text_pk_nulls": "CREATE TABLE t (k TEXT PRIMARY KEY, v TEXT);",
               "text_pk_not_null": "CREATE TABLE t (k TEXT PRIMARY KEY NOT NULL, v TEXT);",
               "without_rowid_pk_nulls":
                   "CREATE TABLE t (k TEXT PRIMARY KEY, v TEXT) WITHOUT ROWID;"}[case]
        con, path, work = fresh(ddl)
        try:
            notnull = [row[3] for row in con.execute("PRAGMA table_info(t)") if row[1] == "k"][0]
            try:
                con.execute("INSERT INTO t (k, v) VALUES (NULL, 'a')")
                con.execute("INSERT INTO t (k, v) VALUES (NULL, 'b')")
                con.commit()
                rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
                out.update({"raised": False, "name": None, "code": None, "notnull": notnull,
                            "rows_after": rows, "result": f"notnull={notnull} rows={rows}"})
            except sqlite3.IntegrityError as exc:
                con.rollback()
                rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
                out.update({"raised": True, "name": exc.sqlite_errorname,
                            "code": exc.sqlite_errorcode, "notnull": notnull, "rows_after": rows,
                            "result": f"raised {exc.sqlite_errorname} {exc.sqlite_errorcode} "
                                      f"rows={rows}"})
        finally:
            close(con, path, work)
    elif case == "integer_pk_nulls":
        con, path, work = fresh("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT);")
        try:
            notnull = [row[3] for row in con.execute("PRAGMA table_info(t)")
                       if row[1] == "id"][0]
            con.execute("INSERT INTO t (id, v) VALUES (NULL, 'a')")
            con.execute("INSERT INTO t (id, v) VALUES (NULL, 'b')")
            con.commit()
            ids = ",".join(str(row[0]) for row in con.execute("SELECT id FROM t ORDER BY id"))
            rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
            out.update({"raised": False, "name": None, "code": None, "notnull": notnull,
                        "rows_after": rows, "ids": ids,
                        "result": f"ids={ids} rows={rows}"})
        finally:
            close(con, path, work)
    elif case == "duplicate_precheck":
        con, path, work = fresh(SEED)
        try:
            found = con.execute(PRECHECK).fetchall()
            parts = [f"{'NULL' if row[0] is None else row[0]}:{row[1]}" for row in found]
            out.update({"raised": False, "groups": len(found),
                        "result": f"groups={len(found)} " + " ".join(parts)})
        finally:
            close(con, path, work)
    elif case == "duplicate_index_refused":
        con, path, work = fresh(SEED)
        try:
            try:
                con.execute("CREATE UNIQUE INDEX ux_users_email ON users(email)")
                out.update({"raised": False, "name": None, "code": None, "result": "no error"})
            except sqlite3.IntegrityError as exc:
                out.update({"raised": True, "name": exc.sqlite_errorname,
                            "code": exc.sqlite_errorcode,
                            "result": f"raised {exc.sqlite_errorname} {exc.sqlite_errorcode} {exc}"})
        finally:
            close(con, path, work)
    else:
        raise SystemExit(f"unknown case {case}")
    return out


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False))
