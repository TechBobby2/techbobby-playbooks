from __future__ import annotations

import sqlite3

import pytest

import sqliteconflict as sc

USERS = ("CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT, "
         "plan TEXT DEFAULT 'free')")
ITEMS = ("CREATE TABLE items (a TEXT, b TEXT, qty INTEGER, PRIMARY KEY(a, b)) WITHOUT ROWID")
PARTIAL = ("CREATE TABLE flags (id INTEGER PRIMARY KEY, email TEXT, active INTEGER);"
           " CREATE UNIQUE INDEX ux_flags ON flags(email) WHERE active = 1")


@pytest.fixture()
def con():
    connection = sqlite3.connect(":memory:")
    connection.executescript(USERS + ";" + ITEMS + ";" + PARTIAL + ";")
    yield connection
    connection.close()


def test_quote_ident_plain():
    assert sc.quote_ident("users") == '"users"'


def test_quote_ident_embedded_quote():
    assert sc.quote_ident('we"ird') == '"we""ird"'


@pytest.mark.parametrize("bad", ["", None, 123])
def test_quote_ident_rejects_non_string_or_empty(bad):
    with pytest.raises(ValueError):
        sc.quote_ident(bad)


def test_unique_indexes_lists_email(con):
    found = sc.unique_indexes(con, "users")
    assert len(found) == 1
    assert found[0]["columns"] == ["email"]
    assert found[0]["origin"] == "u"
    assert found[0]["partial"] is False


def test_unique_indexes_composite_order(con):
    found = sc.unique_indexes(con, "items")
    assert len(found) == 1 and found[0]["columns"] == ["a", "b"]


def test_unique_indexes_marks_partial(con):
    found = sc.unique_indexes(con, "flags")
    assert len(found) == 1 and found[0]["partial"] is True


def test_integer_primary_key_has_no_index_row(con):
    con.execute("CREATE TABLE plain (id INTEGER PRIMARY KEY, v TEXT)")
    assert sc.unique_indexes(con, "plain") == []


def test_unique_indexes_missing_table_is_empty(con):
    assert sc.unique_indexes(con, "absent") == []


def test_conflict_target_for_email(con):
    name = sc.conflict_target_for(con, "users", ["email"])
    assert name is not None and name.startswith("sqlite_autoindex")


def test_conflict_target_for_non_unique_column(con):
    assert sc.conflict_target_for(con, "users", ["name"]) is None


def test_conflict_target_for_partial_index_is_none(con):
    assert sc.conflict_target_for(con, "flags", ["email"]) is None


def test_upsert_inserts_and_returns_one(con):
    assert sc.upsert(con, "users", ["email"],
                     {"email": "a@x", "name": "Ada", "plan": "pro"}) == 1
    con.commit()
    assert con.execute("SELECT id, name, plan FROM users").fetchone() == (1, "Ada", "pro")


def test_upsert_updates_in_place_and_keeps_id(con):
    sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
    sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada L."})
    con.commit()
    assert con.execute("SELECT id, name, plan FROM users").fetchall() == [(1, "Ada L.", "free")]


def test_upsert_composite_key(con):
    sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y", "qty": 1})
    sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y", "qty": 2})
    con.commit()
    assert con.execute("SELECT qty FROM items").fetchall() == [(2,)]
    assert sc.row_count(con, "items") == 1


def test_upsert_do_nothing_conflict_returns_false(con):
    sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
    assert sc.upsert_do_nothing(con, "users", ["email"],
                                 {"email": "a@x", "name": "Other"}) is False
    assert con.execute("SELECT name FROM users").fetchone()[0] == "Ada"


def test_upsert_do_nothing_new_returns_true(con):
    assert sc.upsert_do_nothing(con, "users", ["email"],
                                 {"email": "b@x", "name": "Grace"}) is True


def test_upsert_all_columns_are_keys_behaves_as_do_nothing(con):
    assert sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y"}) == 1
    assert sc.upsert(con, "items", ["a", "b"], {"a": "x", "b": "y"}) == 0
    assert sc.row_count(con, "items") == 1


def test_insert_or_ignore_duplicate(con):
    sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
    assert sc.insert_or_ignore(con, "users", {"email": "a@x", "name": "Other"}) is False
    assert con.execute("SELECT name FROM users").fetchone()[0] == "Ada"


def test_insert_or_ignore_new(con):
    assert sc.insert_or_ignore(con, "users", {"email": "b@x", "name": "Grace"}) is True


def test_insert_or_ignore_swallows_not_null(con):
    con.execute("CREATE TABLE strict (name TEXT NOT NULL)")
    assert sc.insert_or_ignore(con, "strict", {"name": None}) is False
    assert sc.row_count(con, "strict") == 0


def test_insert_or_ignore_raises_on_foreign_key():
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE parent (id INTEGER PRIMARY KEY);"
        " CREATE TABLE child (id INTEGER PRIMARY KEY, pid INTEGER REFERENCES parent(id));"
        " INSERT INTO parent (id) VALUES (1);")
    con.execute("PRAGMA foreign_keys = ON")
    with pytest.raises(sqlite3.IntegrityError) as caught:
        sc.insert_or_ignore(con, "child", {"pid": 99})
    assert caught.value.sqlite_errorname == "SQLITE_CONSTRAINT_FOREIGNKEY"
    assert caught.value.sqlite_errorcode == 787
    assert sc.row_count(con, "child") == 0
    con.close()


def test_recipes_register_never_overwrites():
    import recipes
    con = sqlite3.connect(":memory:")
    con.executescript(recipes.DDL)
    assert recipes.register(con, "a@x", "Ada") is True
    assert recipes.register(con, "a@x", "Mallory") is False
    assert con.execute("SELECT name FROM users").fetchone()[0] == "Ada"
    assert sc.row_count(con, "users") == 1
    con.close()


def test_upsert_do_nothing_does_not_swallow_not_null(con):
    con.execute("CREATE TABLE strict (email TEXT UNIQUE, name TEXT NOT NULL)")
    with pytest.raises(sqlite3.IntegrityError) as caught:
        sc.upsert_do_nothing(con, "strict", ["email"], {"email": "a@x", "name": None})
    assert caught.value.sqlite_errorname == "SQLITE_CONSTRAINT_NOTNULL"


def test_upsert_many_counts_changes(con):
    sc.upsert(con, "users", ["email"], {"email": "a@x", "name": "Ada"})
    changed = sc.upsert_many(con, "users", ["email"], [
        {"email": "a@x", "name": "Ada L."},
        {"email": "b@x", "name": "Grace"},
        {"email": "c@x", "name": "Linus"},
    ])
    assert changed == 3 and sc.row_count(con, "users") == 3


def test_upsert_many_empty_returns_zero(con):
    assert sc.upsert_many(con, "users", ["email"], []) == 0


def test_upsert_many_mismatched_columns_raise(con):
    with pytest.raises(ValueError):
        sc.upsert_many(con, "users", ["email"], [
            {"email": "a@x", "name": "A"},
            {"email": "b@x", "plan": "pro"},
        ])


def test_upsert_many_rolls_back_on_not_null(con):
    con.execute("CREATE TABLE strict (email TEXT UNIQUE, name TEXT NOT NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        sc.upsert_many(con, "strict", ["email"], [
            {"email": "a@x", "name": "A"},
            {"email": "b@x", "name": None},
        ])
    assert sc.row_count(con, "strict") == 0


def test_missing_key_column_raises(con):
    with pytest.raises(ValueError):
        sc.upsert(con, "users", ["email"], {"name": "no email"})


def test_empty_values_raises(con):
    with pytest.raises(ValueError):
        sc.upsert(con, "users", ["email"], {})


def test_partial_index_target_refused(con):
    with pytest.raises(sqlite3.OperationalError) as caught:
        sc.upsert(con, "flags", ["email"], {"email": "a@x", "active": 1})
    assert "ON CONFLICT clause does not match" in str(caught.value)


def test_quoted_table_name_round_trip():
    connection = sqlite3.connect(":memory:")
    connection.execute('CREATE TABLE "we""ird" (k TEXT UNIQUE, v TEXT)')
    sc.upsert(connection, 'we"ird', ["k"], {"k": "a", "v": "1"})
    sc.upsert(connection, 'we"ird', ["k"], {"k": "a", "v": "2"})
    connection.commit()
    assert connection.execute('SELECT v FROM "we""ird"').fetchone()[0] == "2"
    assert sc.row_count(connection, 'we"ird') == 1


def _integrity_error(con, sql):
    try:
        con.execute(sql)
    except sqlite3.IntegrityError as exc:
        return exc
    raise AssertionError("no IntegrityError")


def test_classify_six_constraint_names():
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE t(id INTEGER PRIMARY KEY, email TEXT UNIQUE, name TEXT NOT NULL,"
        " age INTEGER CHECK(age >= 0), p INTEGER REFERENCES p(id));"
        " CREATE TABLE p(id INTEGER PRIMARY KEY);"
        " CREATE TABLE g(id INTEGER PRIMARY KEY, v TEXT);"
        " CREATE TRIGGER gt BEFORE INSERT ON g WHEN new.v = 'bad'"
        " BEGIN SELECT RAISE(ABORT, 'no'); END;")
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("INSERT INTO t(id, email, name, age) VALUES (1, 'a@x', 'A', 1)")
    cases = {
        "unique": "INSERT INTO t(id, email, name, age) VALUES (2, 'a@x', 'B', 1)",
        "primarykey": "INSERT INTO t(id, email, name, age) VALUES (1, 'b@x', 'B', 1)",
        "notnull": "INSERT INTO t(email, name, age) VALUES ('c@x', NULL, 1)",
        "check": "INSERT INTO t(email, name, age) VALUES ('d@x', 'D', -1)",
        "foreignkey": "INSERT INTO t(email, name, age, p) VALUES ('e@x', 'E', 1, 99)",
    }
    for kind, sql in cases.items():
        assert sc.classify(_integrity_error(con, sql)) == kind
    assert sc.classify(_integrity_error(con, "INSERT INTO g(v) VALUES ('bad')")) == "trigger"


def test_error_detail_shape(con):
    con.execute("INSERT INTO users(email, name) VALUES ('a@x', 'A')")
    exc = _integrity_error(con, "INSERT INTO users(email, name) VALUES ('a@x', 'B')")
    assert sc.error_detail(exc) == {
        "type": "IntegrityError",
        "message": "UNIQUE constraint failed: users.email",
        "code": 2067,
        "name": "SQLITE_CONSTRAINT_UNIQUE",
        "kind": "unique",
    }


def test_is_unique_violation_true_for_unique_and_primary_key(con):
    con.execute("INSERT INTO users(id, email, name) VALUES (1, 'a@x', 'A')")
    unique = _integrity_error(con, "INSERT INTO users(email, name) VALUES ('a@x', 'B')")
    primary = _integrity_error(con, "INSERT INTO users(id, email, name) VALUES (1, 'b@x', 'B')")
    assert sc.is_unique_violation(unique) is True
    assert sc.is_unique_violation(primary) is True


def test_is_unique_violation_false_for_not_null(con):
    con.execute("CREATE TABLE strict (name TEXT NOT NULL)")
    exc = _integrity_error(con, "INSERT INTO strict(name) VALUES (NULL)")
    assert sc.is_unique_violation(exc) is False


def test_classify_other_for_operational_error(con):
    try:
        con.execute("SELECT * FROM absent")
    except sqlite3.OperationalError as exc:
        assert sc.classify(exc) == "other"
        assert sc.error_detail(exc)["name"] == "SQLITE_ERROR"


def test_row_count_quoted_table(con):
    con.execute("CREATE TABLE \"a b\" (k TEXT)")
    con.execute("INSERT INTO \"a b\" VALUES ('x')")
    assert sc.row_count(con, "a b") == 1


def test_upsert_many_autocommit_rolls_back():
    con = sqlite3.connect(":memory:", isolation_level=None)
    con.execute("CREATE TABLE strict (email TEXT UNIQUE, name TEXT NOT NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        sc.upsert_many(con, "strict", ["email"], [
            {"email": "a@x", "name": "A"},
            {"email": "b@x", "name": None},
        ])
    assert sc.row_count(con, "strict") == 0
    assert con.in_transaction is False
    con.close()


def test_upsert_many_autocommit_success_is_released():
    con = sqlite3.connect(":memory:", isolation_level=None)
    con.execute("CREATE TABLE users (email TEXT PRIMARY KEY, name TEXT)")
    assert sc.upsert_many(con, "users", ["email"], [
        {"email": "a@x", "name": "A"}, {"email": "b@x", "name": "B"}]) == 2
    assert con.in_transaction is False
    assert sc.row_count(con, "users") == 2
    con.close()


def test_upsert_many_leaves_caller_transaction_open():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE t (k TEXT PRIMARY KEY, v TEXT)")
    con.execute("BEGIN")
    con.execute("INSERT INTO t(k, v) VALUES ('caller', '1')")
    assert sc.upsert_many(con, "t", ["k"], [{"k": "batch", "v": "2"}]) == 1
    assert con.in_transaction is True
    con.rollback()
    assert sc.row_count(con, "t") == 0
    con.close()


def test_upsert_many_failure_keeps_caller_rows():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE strict (email TEXT UNIQUE, name TEXT NOT NULL)")
    con.execute("BEGIN")
    con.execute("INSERT INTO strict(email, name) VALUES ('caller@x', 'C')")
    with pytest.raises(sqlite3.IntegrityError):
        sc.upsert_many(con, "strict", ["email"], [
            {"email": "a@x", "name": "A"},
            {"email": "b@x", "name": None},
        ])
    assert con.execute("SELECT email FROM strict").fetchall() == [("caller@x",)]
    assert con.in_transaction is True
    con.rollback()
    con.close()


def test_classify_rowid_code_as_unique():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE r (a TEXT UNIQUE)")
    con.execute("INSERT INTO r(rowid, a) VALUES (5, 'x')")
    exc = _integrity_error(con, "INSERT INTO r(rowid, a) VALUES (5, 'y')")
    assert exc.sqlite_errorname == "SQLITE_CONSTRAINT_ROWID"
    assert sc.classify(exc) == "unique"
    assert sc.is_unique_violation(exc) is True
    assert sc.error_detail(exc)["code"] == 2579
    con.close()


def test_upsert_null_composite_key_never_conflicts():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE c (a TEXT, b TEXT, v INT, UNIQUE(a, b))")
    sc.upsert(con, "c", ["a", "b"], {"a": "x", "b": None, "v": 1})
    sc.upsert(con, "c", ["a", "b"], {"a": "x", "b": None, "v": 2})
    assert sc.row_count(con, "c") == 2
    con.close()


def test_partial_index_row_leaves_index_on_update():
    con = sqlite3.connect(":memory:")
    con.executescript(
        "CREATE TABLE flags (id INTEGER PRIMARY KEY, email TEXT, active INTEGER);"
        " CREATE UNIQUE INDEX ux_flags ON flags(email) WHERE active = 1;"
        " INSERT INTO flags (email, active) VALUES ('a@x', 1);")
    con.execute("INSERT INTO flags (email, active) VALUES ('a@x', 1) "
                "ON CONFLICT(email) WHERE active = 1 DO UPDATE SET active = 0")
    con.execute("INSERT OR IGNORE INTO flags (email, active) VALUES ('a@x', 1)")
    assert sc.row_count(con, "flags") == 2
    con.close()


def test_upsert_falsy_values():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE kv (k TEXT PRIMARY KEY, v INT, note TEXT)")
    sc.upsert(con, "kv", ["k"], {"k": "", "v": 0, "note": None})
    sc.upsert(con, "kv", ["k"], {"k": "", "v": 1, "note": ""})
    assert con.execute("SELECT v, note FROM kv").fetchall() == [(1, "")]
    assert sc.row_count(con, "kv") == 1
    con.close()
