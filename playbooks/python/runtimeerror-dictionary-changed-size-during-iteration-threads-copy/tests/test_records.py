from __future__ import annotations

import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
TITLE_ERROR = "dictionary changed size during iteration"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host")
    assert host["python"] == "3.12.16"
    assert host["kernel"].startswith("6.12")
    assert host["cpus"] == 4
    assert host["uid"] == 1000
    assert host["python313_installed"] is False
    assert host["python313_path"] == "not found"
    assert host["switch_interval"] == 0.005


def test_experiment_a_counts():
    record = load("02_mutate")
    summary = record["summary"]
    assert record["order"] == ["dict", "defaultdict", "OrderedDict", "set", "list", "deque"]
    assert record["mutations"] == ["add", "delete", "setvalue", "swap", "pop_last"]
    assert summary["cells"] == 30 and summary["runs_each"] == 5
    assert summary["total_runs"] == 150
    assert summary["identical_all"] == 30
    assert summary["runtime_errors"] == 19
    assert summary["returned"] == 10
    assert summary["not_applicable"] == 1
    assert summary["messages"] == {
        "dictionary changed size during iteration": 6,
        "dictionary keys changed during iteration": 2,
        "OrderedDict mutated during iteration": 4,
        "Set changed size during iteration": 3,
        "deque mutated during iteration": 4,
    }


@pytest.mark.parametrize("container", ["dict", "defaultdict"])
def test_dict_family_raises_size_message_for_add_delete_pop_last(container):
    cells = load("02_mutate")["cells"][container]
    for mutation in ("add", "delete", "pop_last"):
        row = cells[mutation]
        assert row["outcome"] == "RuntimeError"
        assert row["message"] == TITLE_ERROR
        assert row["visits"] == 1
        assert row["identical_runs"] == 5


@pytest.mark.parametrize("container", ["dict", "defaultdict"])
def test_dict_swap_keeps_size_and_hits_the_keys_changed_message(container):
    row = load("02_mutate")["cells"][container]["swap"]
    assert row["outcome"] == "RuntimeError"
    assert row["message"] == "dictionary keys changed during iteration"
    assert row["visits"] == 5
    assert row["final_len"] == 5


def test_value_change_never_raises_and_visits_every_item():
    cells = load("02_mutate")["cells"]
    for container in ("dict", "defaultdict", "OrderedDict", "list", "deque"):
        row = cells[container]["setvalue"]
        assert row["outcome"] == "returned" and row["visits"] == 5
        assert row["final_len"] == 5


def test_set_setvalue_is_not_applicable():
    row = load("02_mutate")["cells"]["set"]["setvalue"]
    assert row["outcome"] == "not-applicable"


def test_set_swap_is_silent_and_visits_more_than_five():
    row = load("02_mutate")["cells"]["set"]["swap"]
    assert row["outcome"] == "returned"
    assert row["visits"] == 10
    assert row["final_len"] == 5
    assert row["identical_runs"] == 5


def test_list_silently_skips_and_grows():
    cells = load("02_mutate")["cells"]["list"]
    assert cells["add"]["outcome"] == "returned" and cells["add"]["capped"] is True
    assert cells["add"]["visits"] == 100 and cells["add"]["final_len"] == 104
    assert cells["delete"]["visits"] == 3 and cells["delete"]["final"] == "[1, 3]"
    assert cells["pop_last"]["visits"] == 3 and cells["pop_last"]["final"] == "[0, 1]"
    assert cells["swap"]["final"] == "[1, 3, 'n1', 'n3', 'n5']"


def test_deque_and_ordereddict_raise_their_own_messages():
    cells = load("02_mutate")["cells"]
    for mutation in ("add", "delete", "swap", "pop_last"):
        assert cells["deque"][mutation]["message"] == "deque mutated during iteration"
        assert cells["OrderedDict"][mutation]["message"] == "OrderedDict mutated during iteration"


def test_unpinned_set_runs_vary_by_hash_seed():
    record = load("02_mutate_unpinned")
    assert record["swap"]["visits_min"] < record["swap"]["visits_max"]
    assert record["swap"]["runs"] == 5
    assert all(outcome == "returned" for outcome in record["swap"]["outcomes"])


def test_experiment_b_counts():
    record = load("03_threads")
    summary = record["summary"]
    assert summary["methods"] == 6 and summary["intervals"] == 2
    assert summary["runs_each"] == 5 and summary["total_runs"] == 60
    assert summary["for_005_fail"] == 137
    assert summary["for_1e5_fail"] == 12804
    assert summary["indent_005_fail"] == 89
    assert summary["indent_1e5_fail"] == 3875
    assert summary["cjson_total_fail"] == 0
    assert summary["cjson_invalid"] == 0


def test_experiment_b_no_failure_methods_never_raise_but_can_be_short():
    record = load("03_threads")
    cells = record["cells"]
    for name in ("list@0.005", "list@1e-05", "copy@0.005", "copy@1e-05",
                 "sorted@0.005", "sorted@1e-05", "json_dumps@1e-05"):
        assert cells[name]["failures_total"] == 0
    assert cells["list@1e-05"]["short_total"] == 15987
    assert cells["copy@1e-05"]["short_total"] == 9240
    assert cells["sorted@1e-05"]["short_total"] == 8121
    assert cells["list@1e-05"]["size_min"] == 1999


def test_experiment_b_json_encoders_differ():
    cells = load("03_threads")["cells"]
    c_encoder = cells["json_dumps@1e-05"]
    py_encoder = cells["json_dumps_indent1@1e-05"]
    assert c_encoder["failures_total"] == 0
    assert c_encoder["json_keys_min"] == 1999
    assert py_encoder["failures_total"] == 3875
    assert py_encoder["json_keys_min"] == 1


def test_experiment_b_for_loop_failure_range():
    cell = load("03_threads")["cells"]["for_loop@1e-05"]
    assert cell["attempts_min"] == 2161 and cell["attempts_max"] == 2922
    assert cell["failures_min"] == 2482 and cell["failures_max"] == 2683
    assert set(cell["messages"]) == {
        "RuntimeError: dictionary changed size during iteration",
        "RuntimeError: dictionary keys changed during iteration",
    }


def test_experiment_c_cost_rows():
    record = load("04_cost")
    rows = record["rows"]
    assert record["meta"]["sizes"] == [1000, 100000, 1000000]
    methods = ("items_loop", "list_keys_lookup", "list_items", "copy_items", "lock_items",
               "lock_copy_iter")
    assert record["meta"]["methods"] == list(methods)
    assert rows["1000"]["items_loop"]["median_ms"] == 0.022
    assert rows["100000"]["items_loop"]["median_ms"] == 2.362
    assert rows["1000000"]["items_loop"]["median_ms"] == 24.258
    assert rows["1000000"]["list_keys_lookup"]["median_ms"] == 250.575
    assert rows["1000000"]["list_items"]["median_ms"] == 100.68
    assert rows["1000000"]["copy_items"]["median_ms"] == 36.1
    assert rows["1000000"]["lock_items"]["median_ms"] == 24.369
    assert rows["1000000"]["lock_copy_iter"]["median_ms"] == 35.787
    for size in (1000, 100000, 1000000):
        want = size * (size - 1) // 2
        for method in methods:
            cell = rows[str(size)][method]
            assert len(cell["times_ms"]) == 5
            assert cell["min_ms"] <= cell["median_ms"] <= cell["max_ms"]
            assert cell["totals"] == [want]


def test_quickfix_record():
    record = load("05_quickfix")
    summary = record["summary"]
    assert record["meta"]["changed_lines"] == [15]
    assert record["meta"]["total_lines"] == 19
    assert summary["layouts"] == 5 and summary["total_runs"] == 25
    assert summary["before_rc"] == 1
    assert summary["before_error"] == "RuntimeError: " + TITLE_ERROR
    assert summary["before_clean_rc"] == 0
    assert summary["after_rc"] == 0
    assert summary["after_stdout"] == "sessions left: ['a1', 'c3']"
    assert summary["copy_rc"] == 0 and summary["collect_rc"] == 0
    assert summary["identical_all"] == 5


def test_sources_are_verbatim():
    record = load("05_sources")
    assert record["docs_total"] == 12 and record["source_total"] == 12
    assert record["total"] == 24
    assert record["verified"] == 24 and record["missing"] == []
    keys = {row["key"] for row in record["source_quotes"]}
    assert {"dictiter_check", "dict_keys_changed", "dictiter_scan", "setiter_check",
            "dequeiter_check", "odictiter_check", "json_encoder_choose",
            "json_iterencode_items", "json_c_encoder_loop",
            "json_encoder_313_indent"} <= keys
    assert all(row["url"].startswith("https://docs.python.org/3.12/")
               for row in record["quotes"])
    assert all(row["url"].startswith("https://github.com/python/cpython/blob/")
               for row in record["source_quotes"])


def test_module_checks_all_pass():
    record = load("06_module")
    summary = record["summary"]
    assert summary["checks"] == 26
    assert summary["checks_ok"] == 26
    assert summary["checks_identical"] == 26
    assert summary["stress_writers"] == 2
    assert summary["stress_writes_each"] == 1000
    assert summary["stress_final_len"] == 2000
    assert summary["stress_reader_min"] == 0
    assert summary["stress_reader_max"] == 2000
    for name in ("locked_swap_returns_old_value", "locked_swap_keeps_the_key_count",
                 "locked_swap_missing_raises_keyerror", "locked_swap_missing_inserts_nothing",
                 "locked_mutate_returns_the_result", "locked_mutate_applies_the_batch"):
        assert record["checks"][name]["ok"] is True


def test_experiment_b_json_default_callback():
    record = load("03_default")
    cell = record["cells"]["json_dumps_default@1e-05"]
    assert record["summary"]["total_runs"] == 10
    assert cell["failures_total"] == 0
    assert cell["attempts_total"] == 3090
    assert cell["json_keys_min"] == 1810 and cell["json_keys_max"] == 2461
    assert cell["json_invalid"] == 0
    low = record["cells"]["json_dumps_default@0.005"]
    assert low["failures_total"] == 0 and low["attempts_total"] == 2499
    assert low["json_keys_min"] == 1999 and low["json_keys_max"] == 2000


def test_locked_stress_split_versus_atomic():
    record = load("09_locked")
    cells = record["cells"]
    assert record["summary"]["total_runs"] == 30
    assert cells["split@0.005"]["not_2000_total"] == 34181
    assert cells["split@1e-05"]["not_2000_total"] == 34142
    assert cells["split@0.005"]["not_2000_runs"] == 5
    assert cells["split@1e-05"]["not_2000_runs"] == 5
    for name in ("atomic@0.005", "atomic@1e-05", "batch@0.005", "batch@1e-05"):
        assert cells[name]["not_2000_total"] == 0
        assert cells[name]["len_min"] == 2000 and cells[name]["len_max"] == 2000
        assert cells[name]["error_count"] == 0
    assert cells["atomic@1e-05"]["snapshots_total"] == 56947
    assert cells["batch@1e-05"]["snapshots_total"] == 57066


def test_cursor_probe_records_silent_one_key_returns():
    record = load("10_cursor")
    tiny = record["cells"]["1e-05"]
    assert tiny["min_count"] == 1
    assert tiny["small_returns_le_10"] == 15
    assert tiny["small_kinds"] == {"past_the_end": 15}
    assert tiny["cursor_max"] == 5461
    examples = tiny["examples"]
    assert min(row["di_pos"] for row in examples) == 3246
    assert max(row["di_pos"] for row in examples) == 3434
    assert max(row["usable"] for row in examples) == 3461


def test_edge_probe_record():
    record = load("08_edges")
    summary = record["summary"]
    assert summary["cases"] == 17
    assert summary["ok"] == 17
    assert summary["runs_each"] == 5
    assert summary["total_runs"] == 85
    assert summary["identical_all"] == 17
    assert all(row["ok"] and row["identical_runs"] == 5 for row in record["cases"].values())
    assert record["cases"]["rewrite_identity"]["changed"] == 0
    assert record["cases"]["locked_falsy_mapping"]["snapshot"] == {"a": 1, "b": 2}
