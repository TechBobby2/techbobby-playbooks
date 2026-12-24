"""The recorded cells: counts, repeated runs and the values the article quotes."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_matrix_counts_and_runs():
    data = load("02_matrix")
    assert data["meta"]["cells"] == 26
    assert data["meta"]["runs_each"] == 5
    assert data["meta"]["runs_total"] == 130
    assert len(data["cells"]) == 26
    for cell in data["cells"].values():
        assert cell["identical_runs"] == 5, cell["key"]


def test_matrix_key_facts():
    cells = load("02_matrix")["cells"]
    assert cells["writable"]["first_failure"] == "none"
    assert cells["file_0444"]["first_failure"] == "write"
    assert cells["file_0444"]["write"]["sqlite_errorcode"] == 8
    assert cells["dir_0555_delete"]["write"]["sqlite_errorname"] == "SQLITE_READONLY_DIRECTORY"
    assert cells["dir_0555_wal"]["first_failure"] == "read"
    assert cells["dir_0555_wal_shm"]["first_failure"] == "none"
    assert cells["uri_mode_ro"]["write"]["sqlite_errorcode"] == 8
    assert cells["pragma_query_only"]["write"]["sqlite_errorcode"] == 8
    assert cells["dbmoved_unlink"]["write"]["sqlite_errorcode"] == 1032
    assert cells["file_0000"]["first_failure"] == "connect"
    assert cells["uri_mode_ro_missing"]["connect"]["sqlite_errorcode"] == 14
    assert cells["fix_same_connection"]["write"]["sqlite_errorcode"] == 8
    assert cells["fix_new_connection"]["first_failure"] == "none"
    assert cells["chmod_after_connect"]["first_failure"] == "none"
    assert cells["not_a_database"]["read"]["sqlite_errorcode"] == 26
    assert cells["dev_null"]["write"]["sqlite_errorcode"] == 1544


def test_code_catalogue():
    data = load("03_codes")
    names = {row["name"] for row in data["family"] if row["observed"]}
    assert names == {"SQLITE_READONLY", "SQLITE_READONLY_DIRECTORY", "SQLITE_READONLY_DBMOVED",
                     "SQLITE_READONLY_ROLLBACK"}
    assert data["meta"]["observed_codes"] == 6
    assert data["meta"]["family_observed"] == 4
    assert data["meta"]["family_total"] == 7
    assert len(data["observed"]["SQLITE_READONLY"]["conditions"]) == 11
    assert data["observed"]["SQLITE_READONLY_ROLLBACK"]["conditions"] == ["hot_journal_synced_0444"]
    others = {row["name"]: row for row in data["other"]}
    assert others["SQLITE_CANTOPEN"]["observed"] is True
    assert others["SQLITE_NOTADB"]["observed"] is True
    assert others["SQLITE_BUSY"]["observed"] is False


def test_steps_summary():
    data = load("04_steps")
    assert data["summary"] == {"connect": 3, "read": 4, "write": 14, "none": 5}
    assert sum(data["summary"].values()) == 26
    assert data["read_survives_count"] == 12
    assert "file_0444" in data["read_survives"]


def test_immutable_views():
    data = load("06_immutable")
    cells = data["cells"]
    assert data["meta"]["total_rows"] == 4
    assert cells["normal"]["rows"] == 4
    assert cells["mode_ro"]["rows"] == 4
    assert cells["immutable"]["rows"] == 2
    assert cells["checkpointed_immutable"]["rows"] == 4
    assert cells["normal_write"]["ok"] is True
    for key in ("immutable_write", "mode_ro_write"):
        assert cells[key]["ok"] is False
        assert cells[key]["sqlite_errorcode"] == 8
    for cell in cells.values():
        assert cell["identical_runs"] == 5


def test_timeout_cells():
    data = load("07_timeout")
    meta = data["meta"]
    assert meta == {"cells": 5, "sessions": 3, "rounds_each": 15,
                    "samples_each": 45, "samples_total": 225}
    cells = data["cells"]
    for cell in cells.values():
        assert len(cell["samples_ms"]) == 45
        assert len(cell["session_medians_ms"]) == 3
        assert cell["session_low_ms"] == min(cell["session_medians_ms"])
        assert cell["session_high_ms"] == max(cell["session_medians_ms"])
        assert cell["min_ms"] <= cell["median_ms"] <= cell["p95_ms"] <= cell["max_ms"]
    assert cells["readonly_timeout5"]["sqlite_errorname"] == "SQLITE_READONLY"
    assert cells["readonly_timeout5"]["median_ms"] < 5
    assert cells["locked_timeout5"]["sqlite_errorname"] == "SQLITE_BUSY"
    assert cells["locked_timeout5"]["median_ms"] > 4900
    assert cells["locked_timeout5"]["write_ok_runs"] == 0
    assert cells["locked_timeout0"]["median_ms"] < 5
    assert cells["free_timeout0"]["sqlite_errorname"] is None
    assert cells["free_timeout0"]["write_ok_runs"] == 45


def test_hot_journal_header_is_zero_before_sync():
    cell = load("02_matrix")["cells"]["hot_journal_0444"]
    assert cell["journal_first_byte"] == 0
    assert cell["journal_bytes"] > 0
    assert cell["read"]["ok"] is True and cell["read"]["value"] == 5
    assert cell["write"]["sqlite_errorcode"] == 8


def test_synced_hot_journal_fails_from_select_with_776():
    cell = load("02_matrix")["cells"]["hot_journal_synced_0444"]
    assert cell["journal_magic"] == "d9d505f920a163d7"
    assert cell["journal_first_byte"] == 217
    assert cell["journal_bytes"] > 0
    assert cell["killed_after_sync"] is True
    assert cell["first_failure"] == "read"
    assert cell["read"]["ok"] is False
    assert cell["read"]["sqlite_errorcode"] == 776
    assert cell["read"]["sqlite_errorname"] == "SQLITE_READONLY_ROLLBACK"
    assert cell["write"]["sqlite_errorcode"] == 776
    assert cell["recovered"]["ok"] is True and cell["recovered"]["value"] == 1500
    assert cell["identical_runs"] == 5


def test_preflight_costs():
    data = load("08_preflight")
    cells = data["cells"]
    assert data["meta"]["cells"] == 3
    assert data["meta"]["samples_each"] == 45
    for cell in cells.values():
        assert cell["median_us"] > 0
        assert cell["min_us"] <= cell["median_us"] <= cell["max_us"]


def test_example_outputs():
    data = load("11_example")
    assert data["writable_exit"] == 0
    assert data["readonly_exit"] == 1
    assert "writable: yes" in data["writable"]
    assert "writable: no (database)" in data["readonly"]
    assert "SQLITE_READONLY_DIRECTORY (1544)" in data["explain"]
    assert "not writable" in data["explain"]


def test_preexisting_check():
    data = load("10_preexisting")
    assert data["core_hits"] == []
    assert data["slug_collision"] is False
    assert data["title_collision"] is False
    assert data["new_title_chars"] == 62
    assert data["total_posts"] >= 88
