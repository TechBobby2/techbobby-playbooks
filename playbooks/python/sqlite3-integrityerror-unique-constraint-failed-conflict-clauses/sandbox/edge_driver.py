#!/usr/bin/env python3
"""Edge cases for sqliteconflict.py and SQLite's conflict rules, one case per fresh interpreter."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sqliteconflict as sc  # noqa: E402


def fresh(ddl: str) -> tuple[sqlite3.Connection, str, str]:
    work = tempfile.mkdtemp(prefix="edge-")
    path = os.path.join(work, "e.db")
    con = sqlite3.connect(path)
    con.executescript(ddl)
    return con, path, work


def close(con: sqlite3.Connection, path: str, work: str) -> None:
    con.close()
    os.remove(path)
    os.rmdir(work)


def run(case: str) -> dict:
    users = "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT NOT NULL);"
    partial = ("CREATE TABLE flags (id INTEGER PRIMARY KEY, email TEXT, active INTEGER);"
               " CREATE UNIQUE INDEX ux ON flags(email) WHERE active = 1;")
    out: dict = {"case": case}
    if case == "missing_table":
        con, path, work = fresh(users)
        try:
            out["result"] = "indexes=" + str(sc.unique_indexes(con, "absent"))
        finally:
            close(con, path, work)
    elif case == "partial_target_none":
        con, path, work = fresh(partial)
        try:
            out["result"] = str(sc.conflict_target_for(con, "flags", ["email"]))
        finally:
            close(con, path, work)
    elif case == "partial_upsert_refused":
        con, path, work = fresh(partial)
        try:
            try:
                sc.upsert(con, "flags", ["email"], {"email": "a@x", "active": 1})
                out["result"] = "no error"
            except sqlite3.OperationalError as exc:
                out["result"] = str(exc)
        finally:
            close(con, path, work)
    elif case == "ignore_swallows_not_null":
        con, path, work = fresh(users)
        try:
            inserted = sc.insert_or_ignore(con, "users", {"email": "a@x", "name": None})
            con.commit()
            out["result"] = f"inserted={inserted} rows={sc.row_count(con, 'users')}"
        finally:
            close(con, path, work)
    elif case == "do_nothing_keeps_not_null":
        con, path, work = fresh(users)
        try:
            try:
                sc.upsert_do_nothing(con, "users", ["email"], {"email": "a@x", "name": None})
                out["result"] = "no error"
            except sqlite3.IntegrityError as exc:
                out["result"] = f"{exc.sqlite_errorname}: {exc}"
        finally:
            close(con, path, work)
    elif case == "upsert_many_rolls_back":
        con, path, work = fresh(users)
        try:
            try:
                sc.upsert_many(con, "users", ["email"], [
                    {"email": "a@x", "name": "A"},
                    {"email": "b@x", "name": None},
                ])
                out["result"] = "no error"
            except sqlite3.IntegrityError as exc:
                out["result"] = f"rows={sc.row_count(con, 'users')} {exc.sqlite_errorname}"
        finally:
            close(con, path, work)
    elif case == "operational_classify":
        con, path, work = fresh(users)
        try:
            try:
                con.execute("SELECT * FROM absent")
            except sqlite3.OperationalError as exc:
                out["result"] = f"{sc.classify(exc)}|{sc.is_unique_violation(exc)}|{sc.error_detail(exc)['name']}"
        finally:
            close(con, path, work)
    elif case == "quote_non_string":
        try:
            sc.quote_ident(123)                                     # type: ignore[arg-type]
            out["result"] = "no error"
        except ValueError as exc:
            out["result"] = str(exc)
    elif case == "row_count_quoted":
        con, path, work = fresh('CREATE TABLE "we""ird" (k TEXT);')
        try:
            con.execute('INSERT INTO "we""ird" VALUES (\'a\')')
            out["result"] = str(sc.row_count(con, 'we"ird'))
        finally:
            close(con, path, work)
    elif case == "partial_target_where":
        con, path, work = fresh(partial)
        try:
            con.execute("INSERT INTO flags (email, active) VALUES ('a@x', 1)")
            con.execute("INSERT INTO flags (email, active) VALUES ('a@x', 1) "
                        "ON CONFLICT(email) WHERE active = 1 DO UPDATE SET active = 1")
            con.commit()
            out["result"] = f"rows={sc.row_count(con, 'flags')}"
        finally:
            close(con, path, work)
    elif case == "without_rowid_nothing":
        con, path, work = fresh("CREATE TABLE kv (a TEXT, b TEXT, v INT, PRIMARY KEY(a, b)) WITHOUT ROWID;")
        try:
            sc.upsert_do_nothing(con, "kv", ["a", "b"], {"a": "x", "b": "y", "v": 1})
            second = sc.upsert_do_nothing(con, "kv", ["a", "b"], {"a": "x", "b": "y", "v": 2})
            con.commit()
            out["result"] = f"second={second} v={con.execute('SELECT v FROM kv').fetchone()[0]}"
        finally:
            close(con, path, work)
    elif case == "upsert_many_autocommit_rollback":
        work = tempfile.mkdtemp(prefix="edge-")
        path = os.path.join(work, "e.db")
        con = sqlite3.connect(path, isolation_level=None)
        try:
            con.execute(users)
            try:
                sc.upsert_many(con, "users", ["email"], [
                    {"email": "a@x", "name": "A"},
                    {"email": "b@x", "name": None},
                ])
                out["result"] = "no error"
            except sqlite3.IntegrityError as exc:
                out["result"] = f"rows={sc.row_count(con, 'users')} in_transaction={con.in_transaction} {exc.sqlite_errorname}"
        finally:
            close(con, path, work)
    elif case == "upsert_many_caller_commit_kept":
        con, path, work = fresh("CREATE TABLE t (k TEXT PRIMARY KEY, v TEXT);")
        try:
            con.execute("BEGIN")
            con.execute("INSERT INTO t(k, v) VALUES ('caller', '1')")
            sc.upsert_many(con, "t", ["k"], [{"k": "batch", "v": "2"}])
            still_open = con.in_transaction
            con.rollback()
            out["result"] = f"in_transaction={still_open} rows_after_rollback={sc.row_count(con, 't')}"
        finally:
            close(con, path, work)
    elif case == "upsert_many_caller_error_kept":
        con, path, work = fresh(users)
        try:
            con.execute("BEGIN")
            con.execute("INSERT INTO users(email, name) VALUES ('caller@x', 'C')")
            try:
                sc.upsert_many(con, "users", ["email"], [
                    {"email": "a@x", "name": "A"},
                    {"email": "b@x", "name": None},
                ])
                out["result"] = "no error"
            except sqlite3.IntegrityError as exc:
                out["result"] = (f"caller_rows={sc.row_count(con, 'users')} "
                                 f"in_transaction={con.in_transaction} {exc.sqlite_errorname}")
        finally:
            close(con, path, work)
    elif case == "null_composite_upsert":
        con, path, work = fresh("CREATE TABLE c (a TEXT, b TEXT, v INT, UNIQUE(a, b));")
        try:
            sc.upsert(con, "c", ["a", "b"], {"a": "x", "b": None, "v": 1})
            sc.upsert(con, "c", ["a", "b"], {"a": "x", "b": None, "v": 2})
            con.commit()
            out["result"] = f"rows={sc.row_count(con, 'c')}"
        finally:
            close(con, path, work)
    elif case == "partial_leaves_index":
        con, path, work = fresh(partial)
        try:
            con.execute("INSERT INTO flags (email, active) VALUES ('a@x', 1)")
            con.execute("INSERT INTO flags (email, active) VALUES ('a@x', 1) "
                        "ON CONFLICT(email) WHERE active = 1 DO UPDATE SET active = 0")
            con.execute("INSERT OR IGNORE INTO flags (email, active) VALUES ('a@x', 1)")
            con.commit()
            out["result"] = f"rows={sc.row_count(con, 'flags')}"
        finally:
            close(con, path, work)
    elif case == "falsy_values":
        con, path, work = fresh("CREATE TABLE kv (k TEXT PRIMARY KEY, v INT, note TEXT);")
        try:
            sc.upsert(con, "kv", ["k"], {"k": "", "v": 0, "note": None})
            sc.upsert(con, "kv", ["k"], {"k": "", "v": 1, "note": ""})
            con.commit()
            row = con.execute("SELECT v, note FROM kv").fetchone()
            out["result"] = f"rows={sc.row_count(con, 'kv')} v={row[0]} note={row[1]!r}"
        finally:
            close(con, path, work)
    elif case == "rowid_code":
        con, path, work = fresh("CREATE TABLE r (a TEXT UNIQUE);")
        try:
            con.execute("INSERT INTO r(rowid, a) VALUES (5, 'x')")
            try:
                con.execute("INSERT INTO r(rowid, a) VALUES (5, 'y')")
                out["result"] = "no error"
            except sqlite3.IntegrityError as exc:
                detail = sc.error_detail(exc)
                out["result"] = f"{detail['name']} {detail['code']} {detail['kind']} {sc.is_unique_violation(exc)}"
        finally:
            close(con, path, work)
    else:
        raise SystemExit(f"unknown case {case}")
    return out


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False))
