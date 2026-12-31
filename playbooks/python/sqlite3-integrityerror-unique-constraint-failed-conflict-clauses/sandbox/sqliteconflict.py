"""Small helpers for SQLite UNIQUE conflicts: build the right clause, read the right code."""
from __future__ import annotations

import sqlite3
from typing import Any, Iterable, Mapping, Sequence

_KINDS = {
    "SQLITE_CONSTRAINT_UNIQUE": "unique",
    "SQLITE_CONSTRAINT_ROWID": "unique",
    "SQLITE_CONSTRAINT_PRIMARYKEY": "primarykey",
    "SQLITE_CONSTRAINT_NOTNULL": "notnull",
    "SQLITE_CONSTRAINT_CHECK": "check",
    "SQLITE_CONSTRAINT_FOREIGNKEY": "foreignkey",
    "SQLITE_CONSTRAINT_TRIGGER": "trigger",
}


def quote_ident(name: str) -> str:
    """Return name as a double-quoted SQL identifier; an empty name is refused."""
    if not isinstance(name, str) or not name:
        raise ValueError("identifier must be a non-empty string")
    return '"' + name.replace('"', '""') + '"'


def unique_indexes(con: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    """List every UNIQUE index on table as {name, columns, origin, partial}.

    An INTEGER PRIMARY KEY column has no index row and is therefore not listed;
    expression indexes show a None column name for the expression slot.
    """
    found = []
    for row in con.execute(f"PRAGMA index_list({quote_ident(table)})").fetchall():
        name, unique, origin, partial = row[1], row[2], row[3], row[4]
        if not unique:
            continue
        columns = [info[2] for info in con.execute(
            f"PRAGMA index_info({quote_ident(name)})").fetchall()]
        found.append({"name": name, "columns": columns, "origin": origin,
                      "partial": bool(partial)})
    return found


def conflict_target_for(con: sqlite3.Connection, table: str,
                        columns: Sequence[str]) -> str | None:
    """Return the unique index name whose columns are exactly `columns`, else None."""
    wanted = list(columns)
    for index in unique_indexes(con, table):
        if index["columns"] == wanted and not index["partial"]:
            return index["name"]
    return None


def _insert_sql(table: str, columns: Sequence[str], key_columns: Sequence[str],
                mode: str) -> str:
    if not columns:
        raise ValueError("values must not be empty")
    keys = list(key_columns)
    if not keys:
        raise ValueError("key_columns must not be empty")
    missing = [key for key in keys if key not in columns]
    if missing:
        raise ValueError(f"key columns not in values: {missing}")
    cols = ", ".join(quote_ident(name) for name in columns)
    marks = ", ".join("?" for _ in columns)
    target = ", ".join(quote_ident(name) for name in keys)
    if mode == "nothing":
        return (f"INSERT INTO {quote_ident(table)} ({cols}) VALUES ({marks}) "
                f"ON CONFLICT({target}) DO NOTHING")
    updates = [name for name in columns if name not in keys]
    if not updates:
        return (f"INSERT INTO {quote_ident(table)} ({cols}) VALUES ({marks}) "
                f"ON CONFLICT({target}) DO NOTHING")
    assigns = ", ".join(f"{quote_ident(name)} = excluded.{quote_ident(name)}"
                        for name in updates)
    return (f"INSERT INTO {quote_ident(table)} ({cols}) VALUES ({marks}) "
            f"ON CONFLICT({target}) DO UPDATE SET {assigns}")


def upsert(con: sqlite3.Connection, table: str, key_columns: Sequence[str],
           values: Mapping[str, Any]) -> int:
    """Insert one row, updating the non-key columns on conflict; returns rowcount."""
    columns = list(values.keys())
    sql = _insert_sql(table, columns, key_columns, "update")
    cur = con.execute(sql, [values[name] for name in columns])
    return cur.rowcount


def upsert_do_nothing(con: sqlite3.Connection, table: str,
                      key_columns: Sequence[str], values: Mapping[str, Any]) -> bool:
    """Insert one row unless it conflicts; True when a row was inserted."""
    columns = list(values.keys())
    cur = con.execute(_insert_sql(table, columns, key_columns, "nothing"),
                      [values[name] for name in columns])
    return cur.rowcount == 1


def insert_or_ignore(con: sqlite3.Connection, table: str,
                     values: Mapping[str, Any]) -> bool:
    """INSERT OR IGNORE one row; True when a row was inserted (rowcount 1).

    UNIQUE, NOT NULL and CHECK violations are ignored (rowcount 0); a FOREIGN KEY
    violation still raises sqlite3.IntegrityError.
    """
    if not values:
        raise ValueError("values must not be empty")
    columns = list(values.keys())
    cols = ", ".join(quote_ident(name) for name in columns)
    marks = ", ".join("?" for _ in columns)
    cur = con.execute(
        f"INSERT OR IGNORE INTO {quote_ident(table)} ({cols}) VALUES ({marks})",
        [values[name] for name in columns])
    return cur.rowcount == 1


def upsert_many(con: sqlite3.Connection, table: str, key_columns: Sequence[str],
                rows: Iterable[Mapping[str, Any]]) -> int:
    """Upsert every mapping in rows atomically inside a savepoint; returns rows changed.

    The batch runs between SAVEPOINT and RELEASE, so a constraint error rolls back
    only this batch: on an autocommit connection (isolation_level=None) as well as
    inside a caller's open transaction, which stays open (and is not committed).
    """
    batch = list(rows)
    if not batch:
        return 0
    columns = list(batch[0].keys())
    for row in batch:
        if list(row.keys()) != columns:
            raise ValueError("every row must have the same columns in the same order")
    sql = _insert_sql(table, columns, key_columns, "update")
    before = con.total_changes
    con.execute("SAVEPOINT sqliteconflict_upsert_many")
    try:
        con.executemany(sql, [[row[name] for name in columns] for row in batch])
    except BaseException:
        con.execute("ROLLBACK TO SAVEPOINT sqliteconflict_upsert_many")
        con.execute("RELEASE SAVEPOINT sqliteconflict_upsert_many")
        raise
    con.execute("RELEASE SAVEPOINT sqliteconflict_upsert_many")
    return con.total_changes - before


def classify(exc: BaseException) -> str:
    """Name the constraint behind an IntegrityError by its sqlite_errorname."""
    name = getattr(exc, "sqlite_errorname", "") or ""
    if name in _KINDS:
        return _KINDS[name]
    text = str(exc)
    if text.startswith("UNIQUE constraint failed"):
        return "unique"
    if text.startswith("NOT NULL constraint failed"):
        return "notnull"
    if text.startswith("CHECK constraint failed"):
        return "check"
    if text.startswith("FOREIGN KEY constraint failed"):
        return "foreignkey"
    return "other"


def is_unique_violation(exc: BaseException) -> bool:
    """True for UNIQUE (including ROWID) and PRIMARY KEY violations."""
    return isinstance(exc, sqlite3.IntegrityError) and classify(exc) in ("unique", "primarykey")


def error_detail(exc: BaseException) -> dict[str, Any]:
    """Everything Python 3.12 exposes on a sqlite3 error, as a plain dict."""
    return {
        "type": type(exc).__name__,
        "message": str(exc),
        "code": getattr(exc, "sqlite_errorcode", None),
        "name": getattr(exc, "sqlite_errorname", None),
        "kind": classify(exc) if isinstance(exc, sqlite3.IntegrityError) else "other",
    }


def row_count(con: sqlite3.Connection, table: str) -> int:
    """Number of rows in table."""
    return int(con.execute(f"SELECT count(*) FROM {quote_ident(table)}").fetchone()[0])
