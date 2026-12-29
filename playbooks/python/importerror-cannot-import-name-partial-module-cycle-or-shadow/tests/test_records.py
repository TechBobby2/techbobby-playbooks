"""The recorded results agree with each other: the cases, state, probes and graph."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"


def load(name):
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_host_is_recorded():
    host = load("01_host")
    assert host["python"].startswith("3.12") and host["cpus"] >= 1
    assert host["kernel"] and host["machine"]


def test_cases_all_identical():
    record = load("02_cases")
    assert record["meta"]["cases"] == 26
    assert record["meta"]["runs_each"] == 5
    assert record["meta"]["total_runs"] == 130
    for name, row in record["cases"].items():
        assert row["identical_runs"] == 5, name


def test_case_counts():
    cases = load("02_cases")["cases"]
    failed = [name for name, row in cases.items() if row["failed"]]
    circular = [name for name, row in cases.items() if row["kind"] == "circular-import"]
    assert len(failed) == 16 and len(circular) == 9
    assert cases["from_cycle_a"]["error_class"] == "ImportError"
    assert cases["from_cycle_a"]["attr_name"] == "A" and cases["from_cycle_a"]["module"] == "a"
    assert cases["from_cycle_b"]["attr_name"] == "B" and cases["from_cycle_b"]["module"] == "b"
    assert cases["attr_cycle"]["error_class"] == "AttributeError"
    assert cases["attr_cycle"]["kind"] == "circular-import"
    assert cases["plain_import_cycle"]["failed"] is False
    assert cases["plain_import_cycle"]["stdout"] == "A B"
    assert cases["shadow_random"]["kind"] == "missing-name"
    assert cases["shadow_random"]["hint"] is False
    # The recorded line keeps the full path the interpreter printed, not a stripped name.
    assert cases["shadow_random"]["path"].startswith("/")
    assert cases["shadow_random"]["path"].endswith("/random.py")
    assert cases["shadow_random"]["stderr_last"].endswith("(" + cases["shadow_random"]["path"] + ")")
    assert cases["shadow_json"]["kind"] == "missing-name"
    assert cases["shadow_json"]["hint"] is False
    assert cases["shadow_email"]["kind"] == "missing-module"
    assert cases["shadow_email"]["error_class"] == "ModuleNotFoundError"
    assert "is not a package" in cases["shadow_email"]["stderr_last"]
    assert cases["missing_module"]["error_class"] == "ModuleNotFoundError"
    assert cases["star_all_cycle"]["error_class"] == "AttributeError"
    assert cases["importlib_cycle"]["kind"] == "circular-import"
    assert cases["class_body_cycle"]["kind"] == "circular-import"
    assert cases["class_body_cycle"]["attr_name"] == "Holder"
    assert cases["type_checking_else_cycle"]["kind"] == "circular-import"
    assert cases["type_checking_else_cycle"]["attr_name"] == "A"
    for name in ("deferred_fix", "bottom_fix", "typing_fix", "third_module_fix",
                 "getattr_fix", "try_swallow"):
        assert cases[name]["failed"] is False, name


def test_state_record():
    state = load("03_state")
    assert state["observe"]["initializing"] == "True"
    assert state["observe"]["attrs"] == "-"
    assert state["after_failure"]["a_in_sysmodules"] == "False"
    assert state["after_failure"]["b_in_sysmodules"] == "False"
    assert state["after_failure"]["same_message"] == "True"
    assert state["after_failure"]["fields"]["still_a_in"] == "False"
    assert state["after_success"]["a_initializing"] == "False"
    assert state["after_success"]["b_initializing"] == "False"
    for key in ("observe", "after_failure", "after_success"):
        assert state[key]["identical_runs"] == 5, key


def test_quickfix_commands_are_five():
    record = load("04_quickfix")
    assert record["meta"]["commands"] == 5 == len(record["commands"])
    outputs = [row["stdout"] for row in record["commands"]]
    assert outputs[0] == "False"
    assert outputs[2] == "cycle: a -> b -> a"
    assert outputs[3] == "no cycle"
    assert outputs[4] == "circular-import"
    assert outputs[1].startswith("{")
    for row in record["commands"]:
        assert row["returncode"] == 0 and row["identical_runs"] == 5, row["index"]


def test_snippets():
    snippets = load("04_snippets")
    assert snippets["meta"]["diff_lines"] == [8]
    assert snippets["meta"]["total_lines"] == 28
    assert snippets["files"]["before"]["returncode"] == 1
    assert snippets["files"]["before"]["stdout"] == (
        "ImportError: cannot import name 'A' from partially initialized module 'a'")
    assert snippets["files"]["after"]["returncode"] == 0
    assert snippets["files"]["after"]["stdout"] == "A B"


def test_entry_probe_record():
    entry = load("09_entry")
    summary = entry["summary"]
    assert summary["layouts"] == 7 and summary["entries"] == 3
    assert summary["total_runs"] == 105 and summary["all_identical"] == 21
    assert summary["before_failed"] == 3
    assert summary["deferred_passed"] == 3
    assert summary["bottom_passed"] == 1
    assert summary["subclass_bottom_passed"] == 1
    assert summary["subclass_deferred_passed"] == 3
    assert summary["decorator_bottom_passed"] == 1
    assert summary["decorator_deferred_passed"] == 3
    rows = entry["rows"]
    assert rows["before"]["import_a"]["attr_name"] == "A"
    assert rows["before"]["import_a"]["module"] == "a"
    assert rows["before"]["run_a"]["attr_name"] == "B"
    assert rows["before"]["run_a"]["module"] == "b"
    assert rows["before"]["import_b"]["attr_name"] == "B"
    assert rows["bottom"]["import_a"]["returncode"] == 0
    assert rows["bottom"]["run_a"]["returncode"] == 1
    assert rows["bottom"]["import_b"]["returncode"] == 1
    for layout in ("deferred", "subclass_deferred", "decorator_deferred"):
        assert all(row["returncode"] == 0 for row in rows[layout].values()), layout


def test_attrs_probe_record():
    record = load("10_attrs")
    summary = record["summary"]
    assert summary["scenarios"] == 7 and summary["all_identical"] == 7
    assert summary["with_path"] == 4 and summary["spec_matches_err_path"] == 4
    assert summary["name_in_stdlib"] == 2 and summary["path_in_project"] == 3
    assert summary["top_in_stdlib"] == 3 and summary["not_a_package"] == 1
    assert summary["shadow_flag"] == 1 and summary["package_shadow_flag"] == 1
    attrs = record["scenarios"]
    cycle = attrs["cycle"]
    assert cycle["identical_runs"] == 5
    assert cycle["fields"]["class"] == "ImportError"
    assert cycle["fields"]["name"] == "a"
    assert cycle["fields"]["path"].endswith("/a.py")
    assert cycle["name_in_stdlib"] is False and cycle["path_in_project"] is True
    assert cycle["shadow_flag"] is False and cycle["spec_matches_err_path"] is True
    shadow = attrs["shadow_random"]
    assert shadow["fields"]["name"] == "random"
    assert shadow["fields"]["path"].endswith("/random.py")
    assert shadow["name_in_stdlib"] is True and shadow["path_in_project"] is True
    assert shadow["shadow_flag"] is True and shadow["spec_matches_err_path"] is True
    email_shadow = attrs["shadow_email"]
    assert email_shadow["identical_runs"] == 5
    assert email_shadow["fields"]["class"] == "ModuleNotFoundError"
    assert email_shadow["fields"]["name"] == "email.parser"
    assert email_shadow["fields"]["path"] == "None"
    assert email_shadow["fields"]["top_name"] == "email"
    assert email_shadow["name_in_stdlib"] is False
    assert email_shadow["top_in_stdlib"] is True and email_shadow["not_a_package"] is True
    assert email_shadow["package_shadow_flag"] is True
    assert email_shadow["path_in_project"] is None and email_shadow["shadow_flag"] is False
    missing = attrs["missing_name"]
    assert missing["fields"]["name"] == "a" and missing["fields"]["path"].endswith("/a.py")
    assert missing["name_in_stdlib"] is False and missing["path_in_project"] is True
    assert missing["shadow_flag"] is False and missing["spec_matches_err_path"] is True
    stdlib = attrs["missing_name_stdlib"]
    assert stdlib["fields"]["name"] == "random"
    assert stdlib["fields"]["path"].endswith("/random.py")
    assert stdlib["fields"]["path"] != shadow["fields"]["path"]
    assert stdlib["name_in_stdlib"] is True and stdlib["path_in_project"] is False
    assert stdlib["shadow_flag"] is False and stdlib["spec_matches_err_path"] is True
    attr = attrs["attr_cycle"]
    assert attr["fields"]["class"] == "AttributeError"
    assert attr["fields"]["name"] == "A"
    assert attr["fields"]["obj_type"] == "module"
    assert attr["fields"]["has_path"] == "False"
    assert attr["shadow_flag"] is None
    module_missing = attrs["missing_module"]
    assert module_missing["fields"]["class"] == "ModuleNotFoundError"
    assert module_missing["fields"]["name"] == "nope"
    assert module_missing["fields"]["path"] == "None"
    assert module_missing["path_in_project"] is None
    assert module_missing["shadow_flag"] is False


def test_external_probe_record():
    record = load("12_external")
    summary = record["summary"]
    assert summary["layouts"] == 2 and summary["entries"] == 5
    assert summary["total_runs"] == 50 and summary["all_identical"] == 10
    rows = record["rows"]
    assert rows["before"]["import_a"]["returncode"] == 1
    assert rows["before"]["from_a_import_B"]["kind"] == "circular-import"
    assert rows["after"]["import_a"]["returncode"] == 0
    broken = rows["after"]["from_a_import_B"]
    assert broken["returncode"] == 1 and broken["kind"] == "missing-name"
    assert broken["attr_name"] == "B" and broken["module"] == "a"
    assert broken["partial"] is False and broken["hint"] is False
    assert "cannot import name 'B' from 'a'" in broken["stderr_last"]
    assert rows["after"]["from_a_import_A"]["returncode"] == 0
    assert rows["after"]["from_a_import_get_b"]["returncode"] == 0
    assert rows["after"]["call_get_b"]["stdout"] == "B"


def test_first_loaded_probe_record():
    record = load("13_first_loaded")
    rows = record["rows"]
    assert record["summary"]["rows"] == 6 and record["summary"]["all_identical"] == 6
    for entry in ("run_main", "import_x", "import_a"):
        assert rows["chain_from_a"][entry]["attr_name"] == "A"
        assert rows["chain_from_a"][entry]["module"] == "a"
    for entry in ("run_main", "import_x", "import_b"):
        assert rows["chain_from_b"][entry]["attr_name"] == "B"
        assert rows["chain_from_b"][entry]["module"] == "b"


def test_sources_all_verified():
    record = load("05_sources")
    assert record["missing"] == []
    assert record["verified"] == record["total"] == 29
    assert record["docs_total"] == 15 and record["source_total"] == 14


def test_module_records():
    module = load("06_module")
    assert module["classify"]["from_cycle_a"] == "circular-import"
    assert module["classify"]["not_an_error"] == "unknown"
    assert module["cli"]["bad_text"]["returncode"] == 2
    assert module["cli"]["missing_dir"]["returncode"] == 2
    assert module["cli"]["graph_cycle"]["first"] == "cycle: a -> b -> a"
    assert module["cli"]["graph_chain"]["first"] == "no cycle"
    assert module["edge_cases"]["multiline"]["kind"] == "circular-import"
    assert module["edge_cases"]["unknown_location"]["path"] == "unknown location"
    assert module["explains"]["from_cycle_a"]["cycle"] == ["a", "b", "a"]


def test_thread_probe_record():
    threads = load("08_threads")
    assert threads["meta"]["runs_each"] == 5
    assert threads["summary"]["both_import_error"] == 5
    assert threads["summary"]["exactly_one_hinted"] == 5
    assert threads["summary"]["hint_on_a"] + threads["summary"]["hint_on_b"] == 5
    assert threads["summary"]["timeouts"] == 0
    assert len(threads["runs"]) == 5


def test_graph_summary():
    graph = load("07_graph")
    summary = graph["summary"]
    assert summary["cases"] == 26 and summary["failed"] == 16
    assert summary["graph_cycles"] == 15
    assert summary["failed_and_cycle"] == 8 and summary["failed_no_cycle"] == 8
    assert summary["ok_and_cycle"] == 7 and summary["ok_no_cycle"] == 3
    assert summary["failed_and_cycle"] + summary["failed_no_cycle"] == summary["failed"]
    assert summary["ok_and_cycle"] + summary["ok_no_cycle"] == 26 - summary["failed"]
    assert graph["synthetic"]["function_import_skipped"]["has_cycle"] is False
    assert graph["synthetic"]["main_guard_skipped"]["has_cycle"] is False
    assert graph["synthetic"]["type_checking_skipped"]["has_cycle"] is False
    assert graph["synthetic"]["try_block_counted"]["has_cycle"] is True
    assert graph["synthetic"]["class_body_counted"]["has_cycle"] is True
    assert graph["synthetic"]["type_checking_else_counted"]["has_cycle"] is True
