"""The recorded matrices: every cell, its outcome and its repeat count."""
from __future__ import annotations

import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parent.parent / "results"


def load(name: str) -> dict:
    return json.loads((RESULTS / f"{name}.json").read_text(encoding="utf-8"))


def test_launch_matrix_shape_and_repeat():
    data = load("02_launch")
    meta = data["meta"]
    assert meta["cells"] == 23 and meta["runs_each"] == 7 and meta["runs_total"] == 161
    assert len(data["cells"]) == 23
    for name, cell in data["cells"].items():
        assert cell["identical_runs"] == 7, name
        assert cell["runs"] == 7
    cells = data["cells"]
    ok = sum(1 for c in cells.values() if c["ok"] is True)
    caught = sum(1 for c in cells.values() if c["ok"] is False)
    uncaught_ran = sum(1 for c in cells.values()
                       if c["ok"] is None and c["group"] == "uncaught")
    never = sum(1 for c in cells.values()
                if c["ok"] is None and c["group"] != "uncaught")
    assert (ok, caught, uncaught_ran, never) == (11, 6, 2, 4)
    assert (caught + uncaught_ran) == 8
    for name in ("uncaught_app_main", "uncaught_in_scripts"):
        assert cells[name]["sys_path0_kind"] in ("app/ (script dir)", "scripts/ (script dir)")
    assert all(cells[name]["error_line"].startswith("<python>: Error while finding") for name in (
        "module_other_cwd", "module_subdir_cwd", "safe_path_m", "safe_path_env"))


def test_launch_cells_core_outcomes():
    cells = load("02_launch")["cells"]
    assert cells["script_app_main"]["ok"] is False
    assert cells["script_app_main"]["sys_path0_kind"] == "app/ (script dir)"
    assert cells["script_app_main"]["error"] == "ModuleNotFoundError: No module named 'app'"
    assert cells["module_root"]["ok"] is True
    assert cells["module_root"]["sys_path0_kind"] == "project root"
    assert cells["module_root"]["package"] == "app"
    assert cells["module_other_cwd"]["rc"] == 1
    assert "Error while finding module specification for 'app.main'" in \
        cells["module_other_cwd"]["error_line"]
    assert cells["script_in_scripts"]["sys_path0_kind"] == "scripts/ (script dir)"
    assert cells["script_pythonpath"]["ok"] is True
    assert cells["script_pythonpath"]["sys_path_kinds"][:2] == ["scripts/ (script dir)",
                                                                 "project root"]
    assert cells["module_pythonpath_other"]["ok"] is True
    assert cells["module_pythonpath_other"]["sys_path0_kind"] == "other/ cwd"
    assert cells["safe_path_m"]["rc"] == 1
    assert cells["safe_path_env"]["rc"] == 1
    assert cells["safe_path_with_pythonpath"]["ok"] is True
    assert cells["safe_path_with_pythonpath"]["sys_path0_kind"] == "project root"
    assert cells["isolated_i"]["ok"] is False
    assert cells["isolated_i"]["sys_path0_kind"] == "python312.zip"
    assert cells["isolated_i"]["sys_path_len"] == 4
    assert cells["dash_c_root"]["ok"] is True
    assert cells["dash_c_root"]["sys_path0"] == ""
    assert cells["dash_c_other"]["ok"] is False
    assert cells["stdin_script"]["ok"] is True
    assert cells["symlink_script"]["sys_path0_kind"] == "scripts/ (script dir)"
    assert cells["cron_like"]["ok"] is False
    assert cells["cron_like"]["cwd"] == "<fixture>/home"
    assert cells["venv_pth_script"]["ok"] is True
    assert cells["venv_console_script"]["ok"] is True
    assert cells["venv_console_script"]["sys_path0_kind"] == "venv/bin (script dir)"
    assert cells["venv_console_script"]["sys_path_len"] == 7
    assert cells["quickfix_script"]["ok"] is True
    assert cells["quickfix_script"]["sys_path0_kind"] == "project root"
    assert cells["no_site_m"]["ok"] is True
    assert cells["no_site_m"]["sys_path_len"] == 4
    assert cells["src_pth_c"]["ok"] is True
    assert cells["src_pth_c"]["module_file"] == "<fixture>/proj/src/srclib.py"
    for name in ("uncaught_app_main", "uncaught_in_scripts"):
        assert cells[name]["rc"] == 1
        assert cells[name]["error_line"] == "ModuleNotFoundError: No module named 'app'"


def test_precedence_winners():
    data = load("03_precedence")
    assert data["meta"]["cells"] == 11 and data["meta"]["runs_total"] == 77
    cells = data["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 7, name
    expected = {
        "script_dir_beats_all": "scripts dir",
        "pythonpath_beats_site": "PYTHONPATH",
        "cwd_beats_site": "cwd",
        "cwd_beats_pythonpath": "cwd",
        "isolated_uses_site": "site-packages",
        "site_beats_pth": "site-packages",
        "pth_alphabetical_first": "pth first",
        "pth_skipped_with_S": None,
        "stdlib_shadow_script_dir": "scripts dir json",
        "stdlib_shadow_pythonpath": "PYTHONPATH json",
        "stdlib_wins_isolated": "stdlib",
    }
    assert {name: cells[name]["origin"] for name in expected} == expected
    assert "ModuleNotFoundError: No module named 'conf'" == cells["pth_skipped_with_S"]["error"]
    assert cells["script_dir_beats_all"]["sys_path_kinds"][:2] == ["scripts/ (script dir)",
                                                                   "vendor/ (PYTHONPATH)"]


def test_pycache_values_and_headers():
    data = load("05_pycache")
    assert data["meta"]["cells"] == 13 and data["meta"]["runs_total"] == 91
    cells = data["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 7, name
    assert cells["cold_no_pyc"]["value"] == "v1" and cells["cold_no_pyc"]["pyc_rewritten"] is True
    assert cells["warm_match"]["value"] == "v1" and cells["warm_match"]["pyc_rewritten"] is False
    assert cells["edit_new_mtime"]["value"] == "v2" and cells["edit_new_mtime"]["pyc_rewritten"]
    assert cells["edit_same_second"]["value"] == "v1"
    assert cells["edit_old_mtime_same_size"]["value"] == "v1"
    assert cells["edit_old_mtime_new_size"]["value"] == "version-2"
    assert cells["checked_hash_old_mtime"]["value"] == "v2"
    assert cells["checked_hash_old_mtime"]["pyc_after_mode"] == "checked-hash"
    assert cells["checked_hash_old_mtime"]["pyc_after_flags"] == 3
    assert cells["unchecked_hash_old_mtime"]["value"] == "v1"
    assert cells["unchecked_hash_old_mtime"]["pyc_after_mode"] == "unchecked-hash"
    assert cells["unchecked_hash_old_mtime"]["pyc_after_flags"] == 1
    assert cells["readonly_pycache"]["rc"] == 0
    assert cells["readonly_pycache"]["pyc_after_exists"] is False
    assert cells["dont_write_bytecode"]["pyc_after_exists"] is False
    assert cells["dont_write_bytecode"]["pycache_dir_exists"] is False
    assert cells["init_removed_namespace"]["rc"] == 1
    assert "ImportError: cannot import name 'VALUE' from 'app' (unknown location)" == \
        cells["init_removed_namespace"]["error"]
    assert cells["source_deleted_pyc_only"]["rc"] == 1
    assert "cannot be directly executed" in cells["source_deleted_pyc_only"]["error"]
    assert cells["legacy_pyc_beside_source"]["value"] == "v1"
    assert cells["cold_no_pyc"]["pyc_after_header"] == "cb0d0d0a0000000042682a6b0d000000"
    assert cells["checked_hash_old_mtime"]["pyc_after_header"].startswith("cb0d0d0a03000000")
    assert cells["unchecked_hash_old_mtime"]["pyc_after_header"].startswith("cb0d0d0a01000000")


def test_timing_relations():
    data = load("06_timing")
    tm = data["measurements"]
    assert data["meta"]["runs"] == 7
    assert data["meta"]["bigmod_lines"] == 6000
    assert data["meta"]["bigmod_bytes"] == 99780
    assert data["meta"]["stale_pyc_unchanged"] is True
    for name, row in tm.items():
        assert row["runs"] == 7 and len(row["values"]) == 7, name
        assert row["min"] <= row["median"] <= row["max"], name
    assert tm["import_cold_source"]["median"] > 5 * tm["import_warm_pyc"]["median"]
    assert tm["import_stale_pyc"]["median"] < 2 * tm["import_warm_pyc"]["median"]
    assert tm["lookup_entries_1000"]["median"] > 10 * tm["lookup_entries_0"]["median"]
    assert tm["lookup_entries_0"]["median"] < tm["lookup_entries_100"]["median"] \
        < tm["lookup_entries_1000"]["median"]
    assert tm["startup_no_site"]["median"] < tm["startup_plain"]["median"]
    assert tm["import_checked_hash"]["median"] > tm["import_unchecked_hash"]["median"]


def test_preexisting_and_sources_records():
    pre = load("10_preexisting")
    assert pre["total_posts"] == 85
    assert pre["core_hits"] == []
    assert pre["slug_collision"] is False and pre["title_collision"] is False
    src = load("07_sources")
    assert src["total"] == 25 and src["verified"] == 25 and src["missing"] == []
    assert src["docs_total"] == 18 and src["source_total"] == 7
    example = load("09_example")
    assert "verdict: project_root_missing" in example["plain"]["stdout"]
    assert "verdict: importable" in example["fixed"]["stdout"]
    assert example["plain"]["rc"] == 1 and example["fixed"]["rc"] == 0


def test_pth_import_line_records():
    data = load("04_pth_import")
    assert data["meta"]["cells"] == 6 and data["meta"]["runs_total"] == 42
    cells = data["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 7, name
        assert cell["rc"] == 0, name
    order = cells["import_line_ordering"]
    assert order["origin"] == "pth import a"
    assert order["sys_path_kinds"][-3:] == ["imp_a/ (from import line)",
                                             "imp_b/ (from path line)",
                                             "imp_c/ (from import line)"]
    assert cells["import_line_before_user_code"]["extra"]["hook_a"] is True
    assert cells["import_line_before_user_code"]["extra"]["hook_c"] is True
    assert cells["import_line_tab_separator"]["origin"] == "pth import a"
    assert cells["import_line_sees_sitedir"]["origin"] == "pth import sitedir"
    assert cells["import_line_sees_sitedir"]["sys_path_kinds"].count(
        "extra/ (under site-packages)") == 2
    bad = cells["import_line_error_swallowed"]
    assert bad["origin"] == "pth import a"
    assert bad["extra"] == {"hook_a": False, "hook_c": False, "hook_partial": True}
    assert "Error processing line 1 of" in bad["stderr_head"]
    assert bad["stderr_last"] == "Remainder of file ignored"
    assert cells["import_line_skipped_with_S"]["ok"] is False
    assert cells["import_line_skipped_with_S"]["error"] == "ModuleNotFoundError: No module named 'conf'"


def test_uncaught_records():
    data = load("11_uncaught")
    assert data["meta"]["cells"] == 10 and data["meta"]["runs_total"] == 70
    cells = data["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 7, name
        assert cell["rc"] == 1, name
    heavy = [name for name, cell in cells.items() if cell["has_traceback"]]
    runpy = [name for name, cell in cells.items() if not cell["has_traceback"]]
    assert len(heavy) == 6 and len(runpy) == 4
    for name in heavy:
        assert cells[name]["stderr_last"] == "ModuleNotFoundError: No module named 'app'"
    for name in runpy:
        assert cells[name]["stderr_last"].endswith(
            "Error while finding module specification for 'app.main' "
            "(ModuleNotFoundError: No module named 'app')")


def test_packaging_records():
    data = load("12_packaging")
    assert data["meta"]["cells"] == 8 and data["meta"]["runs_total"] == 56
    cells = data["cells"]
    for name, cell in cells.items():
        assert cell["identical_runs"] == 7, name
    assert cells["zipapp_run_direct"]["ok"] is True
    assert cells["zipapp_run_direct"]["sys_path0_kind"] == "zipapp archive (app.pyz)"
    assert cells["zipapp_python_explicit"]["ok"] is True
    assert cells["zipapp_pythonpath_m"]["ok"] is True
    assert cells["zipapp_pythonpath_m"]["sys_path_kinds"][1] == "zipapp archive (app.pyz)"
    assert cells["zipapp_pythonpath_m"]["package"] == "app"
    ed = cells["editable_import_other_cwd"]
    assert ed["ok"] is True
    assert ed["sys_path_len"] == 5
    assert ed["meta_path"][-1] == "_EditableFinder"
    assert ed["module_file"] == "<work>/editproj/editapp/__init__.py"
    assert cells["editable_isolated_i"]["ok"] is True
    assert cells["editable_with_S"]["rc"] == 1
    assert cells["editable_with_S"]["error"] == "ModuleNotFoundError: No module named 'editapp'"
    assert cells["editable_without_pth"]["ok"] is False
    assert cells["editable_without_pth"]["error"] == "ModuleNotFoundError: No module named 'editapp'"
    files = data["meta"]["editable"]["files"]
    pth = next(entry for entry in files if entry["name"].endswith(".pth"))
    assert pth["parsed"]["entries"] == []
    assert pth["parsed"]["imports"] == [
        "import __editable___editdemo_0_1_0_finder; "
        "__editable___editdemo_0_1_0_finder.install()"]


def test_lookup_detail_records():
    data = load("13_lookup_extra")
    tm = data["measurements"]
    assert data["meta"]["runs"] == 7
    assert len(tm) == 8
    for name, row in tm.items():
        assert row["runs"] == 7 and len(row["values"]) == 7, name
        assert row["min"] <= row["median"] <= row["max"], name
    assert tm["repeat_sys_modules_1000"]["median"] < 0.05
    assert tm["negative_lookup_1000"]["median"] > 5
    assert tm["real_after_negative_1000"]["median"] < 1
    assert tm["second_name_1000"]["median"] < 1
    assert tm["distinct_entries_1000"]["median"] > 5 * tm["distinct_entries_100"]["median"]
    cache = data["meta"]["path_importer_cache"]
    assert cache["missing"] == 1000 and cache["cached_none"] == 1000
