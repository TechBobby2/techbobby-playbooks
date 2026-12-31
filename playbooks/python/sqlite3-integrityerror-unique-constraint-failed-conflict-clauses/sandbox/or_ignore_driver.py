#!/usr/bin/env python3
"""INSERT OR IGNORE against four constraint kinds, one case per fresh interpreter."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sqliteconflict as sc  # noqa: E402
import recipes  # noqa: E402

USERS = ("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, "
         "name TEXT NOT NULL);")
CHECKED = "CREATE TABLE t (id INTEGER PRIMARY KEY, age INTEGER CHECK(age >= 0));"
FAMILY = ("CREATE TABLE parent (id INTEGER PRIMARY KEY);"
          " CREATE TABLE child (id INTEGER PRIMARY KEY, pid INTEGER REFERENCES parent(id));"
          " INSERT INTO parent (id) VALUES (1);")


def fresh(ddl: str, foreign_keys: bool = False) -> tuple[sqlite3.Connection, str, str]:
    work = tempfile.mkdtemp(prefix="ignore-")
    path = os.path.join(work, "i.db")
    con = sqlite3.connect(path)
    con.executescript(ddl)
    if foreign_keys:
        con.execute("PRAGMA foreign_keys = ON")
    return con, path, work


def close(con: sqlite3.Connection, path: str, work: str) -> None:
    con.close()
    os.remove(path)
    os.rmdir(work)


def attempt(out: dict, con: sqlite3.Connection, sql: str, table: str) -> None:
    try:
        cur = con.execute(sql)
        con.commit()
        out.update({"raised": False, "name": None, "code": None, "rowcount": cur.rowcount,
                    "rows_after": sc.row_count(con, table)})
        out["result"] = f"no error rowcount={cur.rowcount} rows={out['rows_after']}"
    except sqlite3.IntegrityError as exc:
        out.update({"raised": True, "name": exc.sqlite_errorname, "code": exc.sqlite_errorcode,
                    "rowcount": None, "rows_after": sc.row_count(con, table)})
        out["result"] = f"raised {exc.sqlite_errorname} {exc.sqlite_errorcode} rows={out['rows_after']}"


def run(case: str) -> dict:
    out: dict = {"case": case}
    if case == "unique":
        con, path, work = fresh(USERS)
        try:
            con.execute("INSERT INTO users (email, name) VALUES ('a@x', 'Ada')")
            con.commit()
            attempt(out, con, "INSERT OR IGNORE INTO users (email, name) "
                              "VALUES ('a@x', 'Other')", "users")
        finally:
            close(con, path, work)
    elif case == "not_null":
        con, path, work = fresh(USERS)
        try:
            attempt(out, con, "INSERT OR IGNORE INTO users (email, name) "
                              "VALUES ('a@x', NULL)", "users")
        finally:
            close(con, path, work)
    elif case == "check":
        con, path, work = fresh(CHECKED)
        try:
            attempt(out, con, "INSERT OR IGNORE INTO t (age) VALUES (-1)", "t")
        finally:
            close(con, path, work)
    elif case == "foreign_key":
        con, path, work = fresh(FAMILY, foreign_keys=True)
        try:
            attempt(out, con, "INSERT OR IGNORE INTO child (pid) VALUES (99)", "child")
        finally:
            close(con, path, work)
    elif case == "foreign_key_multi_row":
        con, path, work = fresh(FAMILY, foreign_keys=True)
        try:
            attempt(out, con, "INSERT OR IGNORE INTO child (pid) VALUES (1), (99)", "child")
        finally:
            close(con, path, work)
    elif case == "register_duplicate":
        con, path, work = fresh(recipes.DDL)
        try:
            first = recipes.register(con, "a@x", "Ada")
            second = recipes.register(con, "a@x", "Mallory")
            name = con.execute("SELECT name FROM users WHERE email = 'a@x'").fetchone()[0]
            rows = sc.row_count(con, "users")
            out.update({"raised": False, "name": None, "code": None,
                        "rowcount": 0 if second else 1, "rows_after": rows,
                        "first": first, "second": second})
            out["result"] = f"first={first} second={second} name={name} rows={rows}"
        finally:
            close(con, path, work)
    else:
        raise SystemExit(f"unknown case {case}")
    return out


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False))
