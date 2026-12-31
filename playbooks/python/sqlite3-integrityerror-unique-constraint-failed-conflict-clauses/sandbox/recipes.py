"""Recipes on three tables: UPSERT, DO NOTHING, OR IGNORE, a composite key, a partial index."""
from __future__ import annotations

import sqlite3

DDL = """
CREATE TABLE users (
    id    INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name  TEXT NOT NULL
);
CREATE TABLE memberships (
    org   TEXT NOT NULL,
    email TEXT NOT NULL,
    role  TEXT NOT NULL,
    PRIMARY KEY (org, email)
) WITHOUT ROWID;
CREATE TABLE invites (
    id     INTEGER PRIMARY KEY,
    email  TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE UNIQUE INDEX ux_invites_active ON invites(email) WHERE active = 1;
"""

SIGNUP_SQL = (
    "INSERT INTO users (email, name) VALUES (?, ?) "
    "ON CONFLICT(email) DO UPDATE SET name = excluded.name"
)


def signup(con: sqlite3.Connection, email: str, name: str) -> None:
    """Profile sync (the Quick fix as a function): create the account or overwrite the name."""
    con.execute(SIGNUP_SQL, (email, name))
    con.commit()


def register(con: sqlite3.Connection, email: str, name: str) -> bool:
    """Signup that never overwrites: False means the email is taken (answer 409 Conflict)."""
    cur = con.execute(
        "INSERT INTO users (email, name) VALUES (?, ?) ON CONFLICT(email) DO NOTHING",
        (email, name))
    con.commit()
    return cur.rowcount == 1


def import_users(con: sqlite3.Connection, rows: list[tuple[str, str]]) -> tuple[int, int]:
    """Insert every new row, skip duplicates, return (inserted, skipped)."""
    inserted = skipped = 0
    with con:
        for email, name in rows:
            cur = con.execute(
                "INSERT OR IGNORE INTO users (email, name) VALUES (?, ?)", (email, name))
            if cur.rowcount == 1:
                inserted += 1
            else:
                skipped += 1
    return inserted, skipped


def add_member(con: sqlite3.Connection, org: str, email: str, role: str) -> None:
    """Composite PRIMARY KEY on a WITHOUT ROWID table: name both key columns."""
    con.execute(
        "INSERT INTO memberships (org, email, role) VALUES (?, ?, ?) "
        "ON CONFLICT(org, email) DO UPDATE SET role = excluded.role",
        (org, email, role))
    con.commit()


def invite(con: sqlite3.Connection, email: str) -> bool:
    """Partial unique index: the conflict target has to repeat its WHERE clause."""
    cur = con.execute(
        "INSERT INTO invites (email, active) VALUES (?, 1) "
        "ON CONFLICT(email) WHERE active = 1 DO UPDATE SET active = excluded.active",
        (email,))
    con.commit()
    return cur.rowcount == 1


def invite_ignore(con: sqlite3.Connection, email: str) -> bool:
    """The same partial index with OR IGNORE: no conflict target to match."""
    cur = con.execute(
        "INSERT OR IGNORE INTO invites (email, active) VALUES (?, 1)", (email,))
    con.commit()
    return cur.rowcount == 1
