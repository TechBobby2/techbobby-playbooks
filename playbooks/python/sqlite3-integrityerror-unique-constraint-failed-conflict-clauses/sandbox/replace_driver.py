#!/usr/bin/env python3
"""INSERT OR REPLACE and foreign-key children / rowid identity, one case per fresh interpreter."""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile


def fresh() -> tuple[sqlite3.Connection, str, str]:
    work = tempfile.mkdtemp(prefix="replace-")
    path = os.path.join(work, "r.db")
    return sqlite3.connect(path), path, work


def close(con: sqlite3.Connection, path: str, work: str) -> None:
    con.close()
    os.remove(path)
    os.rmdir(work)


PARENT = (
    "CREATE TABLE parent (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT);"
    " CREATE TABLE child (id INTEGER PRIMARY KEY, pid INTEGER REFERENCES parent(id) {action});"
    " INSERT INTO parent (email, name) VALUES ('a@x', 'Ada');"
    " INSERT INTO child (pid) VALUES (1);"
)


def family(action: str) -> tuple[sqlite3.Connection, str, str]:
    con, path, work = fresh()
    con.executescript(PARENT.format(action=action))
    return con, path, work


def state(con: sqlite3.Connection) -> tuple:
    parent = con.execute("SELECT id FROM parent").fetchall()
    children = con.execute("SELECT pid FROM child").fetchall()
    return parent, children


def run(case: str) -> dict:
    out: dict = {"case": case}
    if case in ("fk_cascade", "fk_set_null", "fk_restrict", "fk_no_action"):
        action = {"fk_cascade": "ON DELETE CASCADE", "fk_set_null": "ON DELETE SET NULL",
                  "fk_restrict": "ON DELETE RESTRICT", "fk_no_action": "ON DELETE NO ACTION"}[case]
        con, path, work = family(action)
        try:
            con.execute("PRAGMA foreign_keys = ON")
            recursive = con.execute("PRAGMA recursive_triggers").fetchone()[0]
            try:
                con.execute("INSERT OR REPLACE INTO parent (email, name) VALUES ('a@x', 'Ada L.')")
                con.commit()
                parent, children = state(con)
                if case == "fk_cascade":
                    out["result"] = f"parent id {parent[0][0]}, children {len(children)}"
                elif case == "fk_set_null":
                    out["result"] = (f"parent id {parent[0][0]}, children {len(children)}, "
                                     f"pid {'NULL' if children[0][0] is None else children[0][0]}")
                else:
                    raise AssertionError(f"{case} did not raise")
            except sqlite3.IntegrityError as exc:
                parent, children = state(con)
                out["result"] = (f"IntegrityError {exc}, parent id {parent[0][0]}, "
                                 f"children {len(children)}")
            out["recursive_triggers"] = recursive
        finally:
            close(con, path, work)
    elif case == "fk_cascade_off":
        con, path, work = family("ON DELETE CASCADE")
        try:
            foreign_keys = con.execute("PRAGMA foreign_keys").fetchone()[0]
            con.execute("INSERT OR REPLACE INTO parent (email, name) VALUES ('a@x', 'Ada L.')")
            con.commit()
            parent, children = state(con)
            out["result"] = (f"foreign_keys {foreign_keys}, parent id {parent[0][0]}, "
                             f"children {len(children)}, pid {children[0][0]}")
        finally:
            close(con, path, work)
    elif case == "fk_cascade_upsert":
        con, path, work = family("ON DELETE CASCADE")
        try:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("INSERT INTO parent (email, name) VALUES ('a@x', 'Ada L.') "
                        "ON CONFLICT(email) DO UPDATE SET name = excluded.name")
            con.commit()
            parent, children = state(con)
            out["result"] = f"parent id {parent[0][0]}, children {len(children)}"
        finally:
            close(con, path, work)
    elif case == "pk_conflict_replace":
        con, path, work = fresh()
        try:
            con.executescript(
                "CREATE TABLE t (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT);"
                " INSERT INTO t (id, email, name) VALUES (1, 'a@x', 'A');"
                " INSERT INTO t (id, email, name) VALUES (2, 'b@x', 'B');")
            con.execute("INSERT OR REPLACE INTO t (id, email, name) VALUES (1, 'c@x', 'C')")
            ids = [row[0] for row in con.execute("SELECT id FROM t ORDER BY id")]
            out["result"] = f"id {ids[0]} kept, rows {len(ids)}"
        finally:
            close(con, path, work)
    elif case == "unique_conflict_replace":
        con, path, work = fresh()
        try:
            con.executescript(
                "CREATE TABLE t (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT);"
                " INSERT INTO t (id, email, name) VALUES (1, 'a@x', 'A');"
                " INSERT INTO t (id, email, name) VALUES (2, 'b@x', 'B');")
            con.execute("INSERT OR REPLACE INTO t (email, name) VALUES ('b@x', 'B2')")
            rows = con.execute("SELECT id, email FROM t ORDER BY id").fetchall()
            out["result"] = f"id {rows[-1][0]} assigned, rows {len(rows)}"
        finally:
            close(con, path, work)
    elif case == "replace_autoincrement":
        con, path, work = fresh()
        try:
            con.executescript(
                "CREATE TABLE a (id INTEGER PRIMARY KEY AUTOINCREMENT, email TEXT UNIQUE);"
                " INSERT INTO a (email) VALUES ('a@x');")
            con.execute("INSERT OR REPLACE INTO a (email) VALUES ('a@x')")
            new_id = con.execute("SELECT id FROM a").fetchone()[0]
            seq = con.execute("SELECT seq FROM sqlite_sequence WHERE name = 'a'").fetchone()[0]
            out["result"] = f"id {new_id}, seq {seq}"
        finally:
            close(con, path, work)
    elif case == "replace_without_rowid":
        con, path, work = fresh()
        try:
            con.executescript(
                "CREATE TABLE w (a TEXT, b TEXT, v INT, PRIMARY KEY (a, b)) WITHOUT ROWID;"
                " INSERT INTO w (a, b, v) VALUES ('x', 'y', 1);")
            con.execute("INSERT OR REPLACE INTO w (a, b, v) VALUES ('x', 'y', 2)")
            row = con.execute("SELECT v FROM w").fetchone()
            count = con.execute("SELECT count(*) FROM w").fetchone()[0]
            out["result"] = f"rows {count}, v {row[0]}"
        finally:
            close(con, path, work)
    else:
        raise SystemExit(f"unknown case {case}")
    return out


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), ensure_ascii=False))
