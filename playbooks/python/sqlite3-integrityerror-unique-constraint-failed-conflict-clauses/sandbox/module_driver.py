#!/usr/bin/env python3
"""Run sqliteconflict.py's function checks in one fresh interpreter and print JSON."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sqliteconflict as sc  # noqa: E402


def fresh_db(ddl: str) -> tuple[sqlite3.Connection, str, str]:
    workdir = tempfile.mkdtemp(prefix="module-")
    path = os.path.join(workdir, "m.db")
    con = sqlite3.connect(path)
    con.executescript(ddl)
    return con, path, workdir


def close_db(con: sqlite3.Connection, path: str, workdir: str) -> None:
    con.close()
    os.remove(path)
    os.rmdir(workdir)


USERS = ("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT,"
         " plan TEXT DEFAULT 'free');")
ITEMS = ("CREATE TABLE items (a TEXT, b TEXT, qty INTEGER, PRIMARY KEY(a, b)) WITHOUT ROWID;")
PARTIAL = ("CREATE TABLE flags (id INTEGER PRIMARY KEY, email TEXT, active INTEGER);"
           " CREATE UNIQUE INDEX ux_flags ON flags(email) WHERE active = 1;")


def checks() -> list[tuple[str, object]]:
    def run() -> list[tuple[str, object]]:
        out: list[tuple[str, object]] = []

        def check(name, fn):
            try:
                detail = fn()
                out.append((name, {"ok": True, "detail": detail}))
            except Exception as exc:                               # noqa: BLE001
                out.append((name, {"ok": False, "detail": f"{type(exc).__name__}: {exc}"}))

        def q_plain():
            assert sc.quote_ident("users") == '"users"'
            return sc.quote_ident("users")

        def q_quote():
            assert sc.quote_ident('we"ird') == '"we""ird"'
            return sc.quote_ident('we"ird')

        def q_empty():
            try:
                sc.quote_ident("")
            except ValueError:
                return "ValueError"
            raise AssertionError("empty identifier accepted")

        def idx_unique():
            con, path, work = fresh_db(USERS)
            try:
                found = sc.unique_indexes(con, "users")
                assert len(found) == 1 and found[0]["columns"] == ["email"], found
                assert found[0]["origin"] == "u" and found[0]["partial"] is False
                return found[0]["name"]
            finally:
                close_db(con, path, work)

        def idx_composite():
            con, path, work = fresh_db(ITEMS)
            try:
                found = sc.unique_indexes(con, "items")
                assert len(found) == 1 and found[0]["columns"] == ["a", "b"], found
                return found[0]["columns"]
            finally:
                close_db(con, path, work)

        def idx_no_pk():
            con, path, work = fresh_db("CREATE TABLE plain (id INTEGER PRIMARY KEY, v TEXT);")
            try:
                found = sc.unique_indexes(con, "plain")
                assert found == [], found
                return "none"
            finally:
                close_db(con, path, work)

        def idx_partial():
            con, path, work = fresh_db(PARTIAL)
            try:
                found = sc.unique_indexes(con, "flags")
                assert len(found) == 1 and found[0]["partial"] is True, found
                return "partial"
            finally:
                close_db(con, path, work)

        def target_ok():
            con, path, work = fresh_db(USERS)
            try:
                name = sc.conflict_target_for(con, "users", ["email"])
                assert name is not None and name.startswith("sqlite_autoindex"), name
                return name
            finally:
                close_db(con, path, work)

        def target_none():
            con, path, work = fresh_db(USERS)
            try:
                assert sc.conflict_target_for(con, "users", ["name"]) is None
                return "None"
            finally:
                close_db(con, path, work)

        def upsert_insert():
            con, path, work = fresh_db(USERS)
            try:
                rc = sc.upsert(con, "users", ["email"],
                               {"email": "a@x", "name": "Ada", "plan": "pro"})
                con.commit()
                row = con.execute("SELECT id, name, plan FROM users").fetchone()
                assert rc == 1 and row[1:] == ("Ada", "pro"), (rc, row)
                return list(row)
            finally:
                close_db(con, path, work)

        def upsert_update():
            con, path, work = fresh_db(USERS)
            try:
                sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
                con.commit()
                first = con.execute("SELECT id FROM users WHERE email = 'a@x'").fetchone()[0]
                rc = sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada L."})
                con.commit()
                rows = con.execute("SELECT id, name FROM users").fetchall()
                assert rc == 1 and len(rows) == 1 and rows[0] == (first, "Ada L."), (rc, rows)
                return {"id_same": rows[0][0] == first, "name": rows[0][1]}
            finally:
                close_db(con, path, work)

        def upsert_composite():
            con, path, work = fresh_db(ITEMS)
            try:
                sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y", "qty": 1})
                sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y", "qty": 2})
                con.commit()
                row = con.execute("SELECT qty FROM items").fetchone()
                count = con.execute("SELECT count(*) FROM items").fetchone()[0]
                assert row[0] == 2 and count == 1, (row, count)
                return {"qty": row[0], "rows": count}
            finally:
                close_db(con, path, work)

        def nothing_conflict():
            con, path, work = fresh_db(USERS)
            try:
                sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
                con.commit()
                inserted = sc.upsert_do_nothing(con, "users", ["email"],
                                                {"email": "a@x", "name": "Other"})
                con.commit()
                name = con.execute("SELECT name FROM users").fetchone()[0]
                assert inserted is False and name == "Ada", (inserted, name)
                return {"inserted": inserted, "name": name}
            finally:
                close_db(con, path, work)

        def nothing_new():
            con, path, work = fresh_db(USERS)
            try:
                inserted = sc.upsert_do_nothing(con, "users", ["email"],
                                                {"email": "b@x", "name": "Grace"})
                con.commit()
                assert inserted is True
                return {"inserted": inserted}
            finally:
                close_db(con, path, work)

        def upsert_all_keys():
            con, path, work = fresh_db(ITEMS)
            try:
                sql_ok = sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y"})
                con.commit()
                again = sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y"})
                con.commit()
                count = con.execute("SELECT count(*) FROM items").fetchone()[0]
                assert sql_ok == 1 and again == 0 and count == 1, (sql_ok, again, count)
                return {"first": sql_ok, "again": again, "rows": count}
            finally:
                close_db(con, path, work)

        def ignore_duplicate():
            con, path, work = fresh_db(USERS)
            try:
                sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
                con.commit()
                inserted = sc.insert_or_ignore(con, "users", {"email": "a@x", "name": "Other"})
                con.commit()
                name = con.execute("SELECT name FROM users").fetchone()[0]
                assert inserted is False and name == "Ada", (inserted, name)
                return {"inserted": inserted}
            finally:
                close_db(con, path, work)

        def ignore_new():
            con, path, work = fresh_db(USERS)
            try:
                inserted = sc.insert_or_ignore(con, "users", {"email": "b@x", "name": "Grace"})
                con.commit()
                assert inserted is True
                return {"inserted": inserted}
            finally:
                close_db(con, path, work)

        def ignore_fk_raises():
            con, path, work = fresh_db(
                "CREATE TABLE parent (id INTEGER PRIMARY KEY);"
                " CREATE TABLE child (id INTEGER PRIMARY KEY, pid INTEGER REFERENCES parent(id));"
                " INSERT INTO parent (id) VALUES (1);")
            try:
                con.execute("PRAGMA foreign_keys = ON")
                try:
                    sc.insert_or_ignore(con, "child", {"pid": 99})
                except sqlite3.IntegrityError as exc:
                    assert exc.sqlite_errorname == "SQLITE_CONSTRAINT_FOREIGNKEY", exc
                    assert exc.sqlite_errorcode == 787, exc.sqlite_errorcode
                    rows = con.execute("SELECT count(*) FROM child").fetchone()[0]
                    assert rows == 0, rows
                    return f"{exc.sqlite_errorname} {exc.sqlite_errorcode} rows={rows}"
                raise AssertionError("a foreign-key violation was ignored")
            finally:
                close_db(con, path, work)

        def many_ok():
            con, path, work = fresh_db(USERS)
            try:
                sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
                con.commit()
                changed = sc.upsert_many(con, "users", ["email"], [
                    {"email": "a@x", "name": "Ada L."},
                    {"email": "b@x", "name": "Grace"},
                    {"email": "c@x", "name": "Linus"},
                ])
                rows = con.execute("SELECT count(*) FROM users").fetchone()[0]
                assert changed == 3 and rows == 3, (changed, rows)
                return {"changed": changed, "rows": rows}
            finally:
                close_db(con, path, work)

        def many_empty():
            con, path, work = fresh_db(USERS)
            try:
                assert sc.upsert_many(con, "users", ["email"], []) == 0
                return 0
            finally:
                close_db(con, path, work)

        def many_mismatch():
            con, path, work = fresh_db(USERS)
            try:
                try:
                    sc.upsert_many(con, "users", ["email"], [
                        {"email": "a@x", "name": "A"},
                        {"email": "b@x", "plan": "pro"},
                    ])
                except ValueError as exc:
                    assert "same columns" in str(exc)
                    return "ValueError"
                raise AssertionError("mismatched rows accepted")
            finally:
                close_db(con, path, work)

        def classify_codes():
            con, path, work = fresh_db(
                "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT UNIQUE,"
                " name TEXT NOT NULL, age INTEGER CHECK(age >= 0), p INTEGER REFERENCES p(id));"
                " CREATE TABLE p(id INTEGER PRIMARY KEY);"
                " CREATE TABLE g(id INTEGER PRIMARY KEY, v TEXT);"
                " CREATE TRIGGER gt BEFORE INSERT ON g WHEN new.v = 'bad'"
                " BEGIN SELECT RAISE(ABORT, 'no'); END;")
            try:
                con.execute("PRAGMA foreign_keys = ON")
                con.execute("INSERT INTO t(id, email, name, age, p) VALUES (1, 'a@x', 'A', 1, NULL)")
                seen = {}
                attempts = [
                    ("unique", "INSERT INTO t(id, email, name, age) VALUES (2, 'a@x', 'B', 1)"),
                    ("primarykey", "INSERT INTO t(id, email, name, age) VALUES (1, 'b@x', 'B', 1)"),
                    ("notnull", "INSERT INTO t(email, name, age) VALUES ('c@x', NULL, 1)"),
                    ("check", "INSERT INTO t(email, name, age) VALUES ('d@x', 'D', -1)"),
                    ("foreignkey", "INSERT INTO t(email, name, age, p) "
                                   "VALUES ('e@x', 'E', 1, 99)"),
                    ("trigger", "INSERT INTO g(v) VALUES ('bad')"),
                ]
                for kind, sql in attempts:
                    try:
                        con.execute(sql)
                    except sqlite3.IntegrityError as exc:
                        seen[kind] = sc.classify(exc)
                assert seen == {"unique": "unique", "primarykey": "primarykey",
                                "notnull": "notnull", "check": "check",
                                "foreignkey": "foreignkey", "trigger": "trigger"}, seen
                return seen
            finally:
                close_db(con, path, work)

        def unique_predicate():
            con, path, work = fresh_db(USERS)
            try:
                try:
                    con.execute("INSERT INTO users(email, name) VALUES ('a@x', 'A')")
                    con.execute("INSERT INTO users(email, name) VALUES ('a@x', 'B')")
                except sqlite3.IntegrityError as exc:
                    assert sc.is_unique_violation(exc) is True
                    return True
                raise AssertionError("no duplicate")
            finally:
                close_db(con, path, work)

        def non_unique_predicate():
            con, path, work = fresh_db("CREATE TABLE t(name TEXT NOT NULL);")
            try:
                try:
                    con.execute("INSERT INTO t(name) VALUES (NULL)")
                except sqlite3.IntegrityError as exc:
                    assert sc.is_unique_violation(exc) is False
                    return False
                raise AssertionError("no NOT NULL error")
            finally:
                close_db(con, path, work)

        def detail_shape():
            con, path, work = fresh_db(USERS)
            try:
                try:
                    con.execute("INSERT INTO users(email, name) VALUES ('a@x', 'A')")
                    con.execute("INSERT INTO users(email, name) VALUES ('a@x', 'B')")
                except sqlite3.IntegrityError as exc:
                    detail = sc.error_detail(exc)
                    assert detail == {"type": "IntegrityError",
                                      "message": "UNIQUE constraint failed: users.email",
                                      "code": 2067, "name": "SQLITE_CONSTRAINT_UNIQUE",
                                      "kind": "unique"}, detail
                    return detail
                raise AssertionError("no duplicate")
            finally:
                close_db(con, path, work)

        def counts():
            con, path, work = fresh_db(USERS)
            try:
                sc.upsert_many(con, "users", ["email"], [
                    {"email": "a@x", "name": "A"}, {"email": "b@x", "name": "B"}])
                assert sc.row_count(con, "users") == 2
                return 2
            finally:
                close_db(con, path, work)

        def missing_key():
            con, path, work = fresh_db(USERS)
            try:
                try:
                    sc.upsert(con, "users", ["email"], {"name": "no email"})
                except ValueError as exc:
                    assert "key columns" in str(exc)
                    return "ValueError"
                raise AssertionError("missing key accepted")
            finally:
                close_db(con, path, work)

        def empty_values():
            con, path, work = fresh_db(USERS)
            try:
                try:
                    sc.upsert(con, "users", ["email"], {})
                except ValueError as exc:
                    assert "empty" in str(exc)
                    return "ValueError"
                raise AssertionError("empty values accepted")
            finally:
                close_db(con, path, work)

        def weird_table():
            con, path, work = fresh_db('CREATE TABLE "we""ird" (k TEXT UNIQUE, v TEXT);')
            try:
                sc.upsert(con, 'we"ird', ["k"], {"k": "a", "v": "1"})
                sc.upsert(con, 'we"ird', ["k"], {"k": "a", "v": "2"})
                con.commit()
                row = con.execute('SELECT v FROM "we""ird"').fetchone()
                assert row[0] == "2", row
                return row[0]
            finally:
                close_db(con, path, work)

        def partial_upsert_error():
            con, path, work = fresh_db(PARTIAL)
            try:
                try:
                    sc.upsert(con, "flags", ["email"], {"email": "a@x", "active": 1})
                except sqlite3.OperationalError as exc:
                    assert "ON CONFLICT clause does not match" in str(exc), str(exc)
                    return str(exc)
                raise AssertionError("partial index accepted an ON CONFLICT target")
            finally:
                close_db(con, path, work)

        def many_autocommit_rollback():
            work = tempfile.mkdtemp(prefix="module-")
            path = os.path.join(work, "a.db")
            con = sqlite3.connect(path, isolation_level=None)
            try:
                con.execute("CREATE TABLE strict (email TEXT UNIQUE, name TEXT NOT NULL)")
                try:
                    sc.upsert_many(con, "strict", ["email"], [
                        {"email": "a@x", "name": "A"},
                        {"email": "b@x", "name": None},
                    ])
                    raise AssertionError("the failing batch returned")
                except sqlite3.IntegrityError as exc:
                    assert exc.sqlite_errorname == "SQLITE_CONSTRAINT_NOTNULL"
                rows = con.execute("SELECT count(*) FROM strict").fetchone()[0]
                assert rows == 0 and con.in_transaction is False, (rows, con.in_transaction)
                return f"rows={rows} in_transaction={con.in_transaction}"
            finally:
                close_db(con, path, work)

        def many_keeps_outer_tx():
            con, path, work = fresh_db("CREATE TABLE t (k TEXT PRIMARY KEY, v TEXT);")
            try:
                con.execute("BEGIN")
                con.execute("INSERT INTO t(k, v) VALUES ('caller', '1')")
                sc.upsert_many(con, "t", ["k"], [{"k": "batch", "v": "2"}])
                still_open = con.in_transaction
                con.rollback()
                rows = con.execute("SELECT count(*) FROM t").fetchone()[0]
                assert still_open is True and rows == 0, (still_open, rows)
                return f"in_transaction={still_open} rows_after_rollback={rows}"
            finally:
                close_db(con, path, work)

        def many_outer_failure():
            con, path, work = fresh_db("CREATE TABLE strict (email TEXT UNIQUE, name TEXT NOT NULL);")
            try:
                con.execute("BEGIN")
                con.execute("INSERT INTO strict(email, name) VALUES ('caller@x', 'C')")
                try:
                    sc.upsert_many(con, "strict", ["email"], [
                        {"email": "a@x", "name": "A"},
                        {"email": "b@x", "name": None},
                    ])
                    raise AssertionError("the failing batch returned")
                except sqlite3.IntegrityError as exc:
                    assert exc.sqlite_errorname == "SQLITE_CONSTRAINT_NOTNULL"
                caller = con.execute("SELECT count(*) FROM strict").fetchone()[0]
                assert caller == 1 and con.in_transaction is True, (caller, con.in_transaction)
                return f"caller_rows={caller} in_transaction={con.in_transaction}"
            finally:
                close_db(con, path, work)

        def rowid_classify():
            con, path, work = fresh_db("CREATE TABLE r (a TEXT UNIQUE);")
            try:
                con.execute("INSERT INTO r(rowid, a) VALUES (5, 'x')")
                try:
                    con.execute("INSERT INTO r(rowid, a) VALUES (5, 'y')")
                except sqlite3.IntegrityError as exc:
                    detail = sc.error_detail(exc)
                    assert detail["name"] == "SQLITE_CONSTRAINT_ROWID", detail
                    assert detail["code"] == 2579 and detail["kind"] == "unique", detail
                    assert sc.is_unique_violation(exc) is True
                    return f"{detail['name']} {detail['code']} {detail['kind']}"
                raise AssertionError("no rowid conflict")
            finally:
                close_db(con, path, work)

        for name, fn in [
            ("quote_plain", q_plain), ("quote_embedded", q_quote), ("quote_empty", q_empty),
            ("index_unique", idx_unique), ("index_composite", idx_composite),
            ("index_no_pk_row", idx_no_pk), ("index_partial", idx_partial),
            ("target_found", target_ok), ("target_missing", target_none),
            ("upsert_insert", upsert_insert), ("upsert_update", upsert_update),
            ("upsert_composite", upsert_composite), ("upsert_atomic_do_nothing", nothing_conflict),
            ("upsert_do_nothing_new", nothing_new), ("upsert_all_keys", upsert_all_keys),
            ("ignore_duplicate", ignore_duplicate), ("ignore_new", ignore_new),
            ("ignore_fk_raises", ignore_fk_raises),
            ("many_ok", many_ok), ("many_empty", many_empty), ("many_mismatch", many_mismatch),
            ("classify_six", classify_codes), ("is_unique_true", unique_predicate),
            ("is_unique_false", non_unique_predicate), ("error_detail_shape", detail_shape),
            ("row_count", counts), ("missing_key", missing_key), ("empty_values", empty_values),
            ("quoted_table", weird_table), ("partial_target_refused", partial_upsert_error),
            ("many_autocommit_rollback", many_autocommit_rollback),
            ("many_keeps_outer_tx", many_keeps_outer_tx),
            ("many_outer_failure", many_outer_failure),
            ("rowid_classify", rowid_classify),
        ]:
            check(name, fn)
        return out

    return run()


def stress() -> dict:
    ddl = "CREATE TABLE s(k INTEGER PRIMARY KEY, v INTEGER);"
    workdir = tempfile.mkdtemp(prefix="modstress-")
    path = os.path.join(workdir, "s.db")
    con = sqlite3.connect(path)
    con.executescript(ddl)
    con.commit()
    con.close()
    counts = {"attempts": 0, "errors": 0}
    lock = threading.Lock()
    stop = time.perf_counter() + 0.4

    def worker(tid: int) -> None:
        local = sqlite3.connect(path, timeout=10.0)
        made = 0
        errors = 0
        i = 0
        while time.perf_counter() < stop:
            try:
                sc.upsert(local, "s", ["k"], {"k": (i + tid * 7919) % 50, "v": tid * 1_000_000 + i})
                local.commit()
                made += 1
            except sqlite3.Error:
                errors += 1
            i += 1
        local.close()
        with lock:
            counts["attempts"] += made
            counts["errors"] += errors

    threads = [threading.Thread(target=worker, args=(tid,)) for tid in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    con = sqlite3.connect(path)
    rows = con.execute("SELECT count(*) FROM s").fetchone()[0]
    con.close()
    os.remove(path)
    os.rmdir(workdir)
    return {"attempts": counts["attempts"], "errors": counts["errors"], "rows": rows}


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "checks"
    if mode == "stress":
        print(json.dumps(stress(), ensure_ascii=False))
        return 0
    results = checks()
    print(json.dumps({"checks": [{"name": name, **data} for name, data in results]},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
