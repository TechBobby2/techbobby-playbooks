from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["kernel"].startswith("6.12")
    assert host["sqlite"] == "3.46.1"
    assert host["threadsafety"] == 3
    assert host["journal_mode_default"] == "delete"
    assert host["foreign_keys_default"] == 0
    assert host["recursive_triggers_default"] == 0
    assert host["busy_timeout_default"] == 5000
    assert host["cpus"] == 4
    assert host["python313_installed"] is False


def test_experiment_a_counts():
    record = load("02_constraints")
    summary = record["summary"]
    assert len(record["order"]) == 16
    assert summary["cases"] == 16 and summary["runs_each"] == 5
    assert summary["total_runs"] == 80
    assert summary["raised"] == 12 and summary["allowed"] == 4
    assert summary["identical_cells"] == 16
    assert summary["distinct_codes"] == 6
    assert summary["title_message_cases"] == 8 and summary["other_message_cases"] == 4
    assert summary["error_names"] == {
        "SQLITE_CONSTRAINT_PRIMARYKEY": 3,
        "SQLITE_CONSTRAINT_UNIQUE": 5,
        "SQLITE_CONSTRAINT_NOTNULL": 1,
        "SQLITE_CONSTRAINT_CHECK": 1,
        "SQLITE_CONSTRAINT_FOREIGNKEY": 1,
        "SQLITE_CONSTRAINT_TRIGGER": 1,
    }


def test_experiment_a_codes_and_messages():
    cells = load("02_constraints")["cells"]
    assert cells["pk_integer"]["code"] == 1555
    assert cells["pk_integer"]["name"] == "SQLITE_CONSTRAINT_PRIMARYKEY"
    assert cells["pk_text"]["message"] == "UNIQUE constraint failed: t.id"
    assert cells["unique_col"]["code"] == 2067
    assert cells["unique_composite"]["message"] == "UNIQUE constraint failed: t.a, t.b"
    assert cells["expr_index"]["message"] == "UNIQUE constraint failed: index 'ux'"
    assert cells["not_null"]["message"] == "NOT NULL constraint failed: t.name"
    assert cells["check"]["message"] == "CHECK constraint failed: age >= 0"
    assert cells["foreign_key"]["message"] == "FOREIGN KEY constraint failed"
    assert cells["trigger_raise"]["message"] == "value rejected by tr"
    assert cells["without_rowid"]["code"] == 1555


def test_experiment_a_non_raising():
    cells = load("02_constraints")["cells"]
    for case in ("unique_null", "unique_null_composite", "unique_binary", "partial_inactive"):
        assert cells[case]["raised"] is False
        assert cells[case]["rows_after"] == 2
    assert cells["expr_index"]["raised"] is True


def test_experiment_b_counts():
    record = load("03_clauses")
    summary = record["summary"]
    assert len(record["order"]) == 8
    assert summary["total_runs"] == 40
    assert summary["identical_cells"] == 8
    assert summary["raised"] == 4 and summary["no_exception"] == 4
    assert summary["tx_ended_with_rollback"] is True
    assert summary["tx_kept_after_abort"] is True


def test_experiment_b_ids_and_triggers():
    cells = load("03_clauses")["cells"]
    assert cells["replace"]["id_after"] == 2
    assert cells["replace"]["audit"] == [["insert", "a@x"]]
    assert cells["replace"]["recursive_audit"] == [["delete", "a@x"], ["insert", "a@x"]]
    assert cells["upsert_update"]["id_after"] == 1
    assert cells["upsert_update"]["audit"] == [["update", "a@x"]]
    assert cells["default_abort"]["audit"] == []
    assert cells["ignore"]["id_after"] == 1


def test_experiment_b_multi_row():
    cells = load("03_clauses")["cells"]
    assert cells["default_abort"]["multi_emails"] == ["a@x"]
    assert cells["rollback"]["multi_emails"] == ["a@x"]
    assert cells["fail"]["multi_emails"] == ["a@x", "ok1@x"]
    assert cells["ignore"]["multi_emails"] == ["a@x", "ok1@x", "ok3@x"]
    assert cells["replace"]["multi_emails"] == ["a@x", "ok1@x", "ok3@x"]
    assert cells["upsert_update"]["multi_emails"] == ["a@x", "ok1@x", "ok3@x"]


def test_experiment_b_rowcounts():
    cells = load("03_clauses")["cells"]
    assert cells["ignore"]["rowcount"] == 0
    assert cells["upsert_nothing"]["rowcount"] == 0
    assert cells["replace"]["rowcount"] == 1
    assert cells["upsert_update"]["rowcount"] == 1
    assert cells["default_abort"]["raised"] is True


def test_race_summary():
    record = load("04_race")
    summary = record["summary"]
    assert summary["methods"] == 4 and summary["runs_each"] == 5
    assert summary["total_runs"] == 20
    assert summary["threads"] == 4 and summary["iterations"] == 200
    assert summary["attempts"] == 800
    assert summary["check_uncaught_median"] == 2
    assert summary["check_uncaught_min"] == 0
    assert summary["check_uncaught_max"] == 5
    assert summary["check_locked_total"] == 0
    assert summary["insert_update_integrity_median"] == 600
    assert summary["insert_ignore_ignored_median"] == 600
    assert summary["upsert_uncaught_median"] == 0
    assert summary["rows_median"] == 200
    assert summary["all_rows_equal"] is True
    assert summary["no_locked_errors"] is True


def test_cost_summary():
    record = load("05_cost")
    assert record["meta"]["sizes"] == [1000, 10000, 100000]
    assert record["meta"]["reps"] == 5
    assert record["summary"]["methods"] == 5
    assert record["summary"]["total_cells"] == 15
    for size in ("1000", "10000", "100000"):
        for method in ("try_error", "select_insert", "or_ignore", "upsert", "or_replace"):
            row = record["rows"][size][method]
            assert row["rows"] == int(size)
            assert row["min_ms"] <= row["median_ms"] <= row["max_ms"]
    big = record["rows"]["100000"]
    assert big["select_insert"]["median_ms"] > big["or_ignore"]["median_ms"]
    assert big["try_error"]["median_ms"] > big["or_ignore"]["median_ms"]


def test_quickfix_summary():
    record = load("06_quickfix")
    summary = record["summary"]
    assert summary["layouts"] == 5 and summary["runs_each"] == 5
    assert summary["total_runs"] == 25
    assert summary["before_rc"] == 1 and summary["before_identical"] == 5
    assert summary["before_clean_rc"] == 0
    assert summary["after_rc"] == 0 and summary["after_identical"] == 5
    assert summary["or_ignore_rc"] == 0 and summary["catch_update_rc"] == 0
    assert summary["changed_lines"] == [14]
    assert summary["total_lines"] == 26
    assert summary["before_error"] == "sqlite3.IntegrityError: UNIQUE constraint failed: users.email"
    assert summary["after_stdout"] == "users: 1 rows, ada@example.com -> Ada L."


def test_sources_verified():
    record = load("07_sources")
    assert record["total"] == record["verified"] == 19
    assert record["docs_total"] == 15 and record["source_total"] == 4
    assert all(quote["verified"] for quote in record["quotes"])


def test_module_record():
    record = load("08_module")
    summary = record["summary"]
    assert summary["checks"] == 34 and summary["checks_ok"] == 34
    assert summary["checks_identical"] == 34
    assert summary["stress_runs"] == 5
    assert summary["stress_errors"] == 0
    assert summary["stress_rows"] == [50, 50, 50, 50, 50]
    assert all(1000 < value < 100000 for value in summary["stress_snapshots_5"])


def test_edges_record():
    record = load("09_edges")
    assert record["summary"]["cases"] == 18
    assert record["summary"]["runs_each"] == 5
    assert record["summary"]["total_runs"] == 90
    assert record["summary"]["identical"] == 18
    assert record["cases"]["partial_upsert_refused"]["result"] == (
        "ON CONFLICT clause does not match any PRIMARY KEY or UNIQUE constraint")
    assert record["cases"]["ignore_swallows_not_null"]["result"] == "inserted=False rows=0"
    assert record["cases"]["partial_target_where"]["result"] == "rows=1"
    assert record["cases"]["upsert_many_rolls_back"]["result"] == \
        "rows=0 SQLITE_CONSTRAINT_NOTNULL"
    assert record["cases"]["upsert_many_autocommit_rollback"]["result"] == \
        "rows=0 in_transaction=False SQLITE_CONSTRAINT_NOTNULL"
    assert record["cases"]["upsert_many_caller_commit_kept"]["result"] == \
        "in_transaction=True rows_after_rollback=0"
    assert record["cases"]["upsert_many_caller_error_kept"]["result"] == \
        "caller_rows=1 in_transaction=True SQLITE_CONSTRAINT_NOTNULL"
    assert record["cases"]["null_composite_upsert"]["result"] == "rows=2"
    assert record["cases"]["partial_leaves_index"]["result"] == "rows=2"
    assert record["cases"]["falsy_values"]["result"] == "rows=1 v=1 note=''"
    assert record["cases"]["rowid_code"]["result"] == "SQLITE_CONSTRAINT_ROWID 2579 unique True"


def test_sync_full_record():
    record = load("11_sync_full")
    assert record["meta"]["size"] == 10000 and record["meta"]["sync"] == "FULL"
    assert record["meta"]["reps"] == 5
    assert record["summary"]["rows_each"] == 10000
    assert record["summary"]["order"] == [
        "or_ignore", "or_replace", "upsert", "try_error", "select_insert"]
    for method in ("try_error", "select_insert", "or_ignore", "upsert", "or_replace"):
        row = record["rows"][method]
        assert row["rows"] == 10000
        assert row["min_ms"] <= row["median_ms"] <= row["max_ms"]


def test_replace_fk_record():
    record = load("12_replace_fk")
    assert record["summary"]["cases"] == 10
    assert record["summary"]["total_runs"] == 50
    assert record["summary"]["identical"] == 10
    cases = record["cases"]
    assert cases["fk_cascade"]["result"] == "parent id 2, children 0"
    assert cases["fk_set_null"]["result"] == "parent id 2, children 1, pid NULL"
    assert cases["fk_restrict"]["result"] == (
        "IntegrityError FOREIGN KEY constraint failed, parent id 1, children 1")
    assert cases["fk_no_action"]["result"] == cases["fk_restrict"]["result"]
    assert cases["fk_cascade_off"]["result"] == (
        "foreign_keys 0, parent id 2, children 1, pid 1")
    assert cases["fk_cascade_upsert"]["result"] == "parent id 1, children 1"
    assert cases["pk_conflict_replace"]["result"] == "id 1 kept, rows 2"
    assert cases["unique_conflict_replace"]["result"] == "id 3 assigned, rows 2"
    assert cases["replace_autoincrement"]["result"] == "id 2, seq 2"
    assert cases["replace_without_rowid"]["result"] == "rows 1, v 2"
    for case in ("fk_cascade", "fk_set_null", "fk_restrict", "fk_no_action"):
        assert cases[case]["recursive_triggers"] == 0


def test_or_ignore_record():
    record = load("13_or_ignore")
    summary = record["summary"]
    assert summary["cases"] == 6 and summary["runs_each"] == 5
    assert summary["total_runs"] == 30 and summary["identical"] == 6
    assert summary["ignored"] == 3 and summary["raised"] == 2
    assert summary["fk_name"] == "SQLITE_CONSTRAINT_FOREIGNKEY" and summary["fk_code"] == 787
    cases = record["cases"]
    assert cases["unique"]["result"] == "no error rowcount=0 rows=1"
    assert cases["not_null"]["result"] == "no error rowcount=0 rows=0"
    assert cases["check"]["result"] == "no error rowcount=0 rows=0"
    assert cases["foreign_key"]["result"] == "raised SQLITE_CONSTRAINT_FOREIGNKEY 787 rows=0"
    assert cases["foreign_key_multi_row"]["result"] == (
        "raised SQLITE_CONSTRAINT_FOREIGNKEY 787 rows=0")
    assert cases["register_duplicate"]["result"] == "first=True second=False name=Ada rows=1"


def test_schema_quirks_record():
    record = load("14_schema_quirks")
    summary = record["summary"]
    assert summary["cases"] == 6 and summary["runs_each"] == 5
    assert summary["total_runs"] == 30 and summary["identical"] == 6
    assert summary["integer_pk_null_rows"] == 2
    assert summary["text_pk_null_rows"] == 2 and summary["duplicate_groups"] == 2
    cases = record["cases"]
    assert cases["integer_pk_nulls"]["result"] == "ids=1,2 rows=2"
    assert cases["integer_pk_nulls"]["raised"] is False
    assert cases["integer_pk_nulls"]["notnull"] == 0
    assert cases["text_pk_nulls"]["result"] == "notnull=0 rows=2"
    assert cases["text_pk_not_null"]["result"] == (
        "raised SQLITE_CONSTRAINT_NOTNULL 1299 rows=0")
    assert cases["without_rowid_pk_nulls"]["result"] == (
        "raised SQLITE_CONSTRAINT_NOTNULL 1299 rows=0")
    assert cases["duplicate_precheck"]["result"] == "groups=2 NULL:2 a@x:2"
    assert cases["duplicate_index_refused"]["result"] == (
        "raised SQLITE_CONSTRAINT_UNIQUE 2067 UNIQUE constraint failed: users.email")


def test_preexisting_record():
    record = load("10_preexisting")
    assert record["total_posts"] == 102
    assert record["slug_collision"] is False
    assert record["title_collision"] is False
    assert record["title_hits"] == []
    assert record["new_title_chars"] == 70
    assert len(record["core_mentions"]) == 1
    assert record["core_mentions"][0]["id"] == 1421


def test_gates_record_when_present():
    path = RESULTS / "90_gates.json"
    if not path.exists():
        return
    gates = json.loads(path.read_text(encoding="utf-8"))
    failed = [name for name, gate in gates.items() if gate["exit"] != 0]
    assert failed == []
