"""The recorded cells: every boundary the article prints is checked against its result file."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name: str) -> dict:
    suffix = "" if name.endswith(".json") else ".json"
    return json.loads((RESULTS / (name + suffix)).read_text(encoding="utf-8"))


def test_host_matches_this_interpreter():
    import platform
    import resource
    import sys

    host = load("01_host")
    assert host["python"] == platform.python_version()
    assert host["implementation"] == "CPython"
    assert host["recursion_limit"] == sys.getrecursionlimit() == 1000
    assert host["thread_stack_setting"] == 0
    if platform.release() == host["kernel"]:
        soft, _hard = resource.getrlimit(resource.RLIMIT_STACK)
        assert host["stack_soft_bytes"] == soft


def test_python_limit_cells_are_limit_minus_two():
    data = load("02_pylimit")
    cells = data["cells"]
    assert data["meta"] == {"cells": 11, "edge_cells": 6, "runs_each": 5, "runs_total": 85}
    for key, cell in cells.items():
        if key.startswith("limit_") or key == "default":
            assert cell["deepest"] == cell["limit"] - 2, key
            assert cell["message"] == "maximum recursion depth exceeded"
        assert cell["identical_runs"] == 5
    assert cells["default"]["limit"] == 1000
    assert cells["thread_default"]["deepest"] == 995
    assert cells["thread_at_main_900"]["deepest"] == 995
    assert cells["limit_1000000"]["deepest"] == 999998


def test_python_limit_edges():
    edges = load("02_pylimit")["edges"]
    assert edges["set_limit_0"]["type"] == "ValueError"
    assert edges["set_limit_0"]["message"] == "recursion limit must be greater or equal than 1"
    assert edges["set_limit_neg1"]["type"] == "ValueError"
    assert edges["set_limit_1"]["type"] == "RecursionError"
    assert edges["set_limit_1"]["message"] == (
        "cannot set the recursion limit to 1 at the recursion depth 1: the limit is too low")
    assert edges["set_limit_below_depth"]["message"] == (
        "cannot set the recursion limit to 30 at the recursion depth 52: the limit is too low")
    assert edges["set_limit_huge"]["ok"] is True
    assert edges["set_limit_huge"]["limit"] == 1000000000
    for cell in edges.values():
        assert cell["identical_runs"] == 5


def test_c_limit_boundaries():
    data = load("03_climit")
    cells = data["cells"]
    assert data["meta"]["cells"] == 8
    assert data["meta"]["runs_each"] == 5
    expected = {
        "repr_list": (9996, 9997),
        "str_list": (9996, 9997),
        "json_decode_array": (9997, 9998),
        "json_decode_object": (9997, 9998),
        "json_encode_list": (9996, 9997),
        "pickle_dumps_list": (4998, 4999),
        "deepcopy_list": (498, 499),
        "deepcopy_list_limit_10000": (4998, 4999),
    }
    for key, (last_ok, first_fail) in expected.items():
        cell = cells[key]
        assert (cell["last_ok_depth"], cell["first_fail_depth"]) == (last_ok, first_fail), key
        assert cell["ok_identical_runs"] == 5
        assert cell["fail_identical_runs"] == 5
        assert cell["fail_record"]["type"] == "RecursionError"
    assert cells["deepcopy_list"]["python_limit"] == 1000
    assert cells["deepcopy_list_limit_10000"]["python_limit"] == 10000
    assert "while getting the repr of an object" in cells["repr_list"]["fail_record"]["message"]
    assert "while decoding a JSON array from a unicode string" in \
        cells["json_decode_array"]["fail_record"]["message"]
    assert "while decoding a JSON object from a unicode string" in \
        cells["json_decode_object"]["fail_record"]["message"]
    assert "while encoding a JSON object" in cells["json_encode_list"]["fail_record"]["message"]
    assert "while pickling an object" in cells["pickle_dumps_list"]["fail_record"]["message"]


def test_c_limit_is_independent_of_python_limit():
    control = load("03_climit")["control"]
    assert control["repr_at_9996_limit_1e6"]["ok"] is True
    assert control["repr_at_9996_limit_1e6"]["identical_runs"] == 5
    assert control["repr_at_9997_limit_1e6"]["ok"] is False
    assert control["repr_at_9997_limit_1e6"]["message"] == (
        "maximum recursion depth exceeded while getting the repr of an object")
    assert control["repr_at_9997_limit_1e6"]["identical_runs"] == 5


def test_stack_cells_and_derived():
    data = load("04_stack")
    cells = data["cells"]
    expected = {
        "32768": (32, 141, 142), "65536": (64, 311, 312), "131072": (128, 653, 654),
        "262144": (256, 1335, 1336), "524288": (512, 2701, 2702),
        "1048576": (1024, 5431, 5432),
    }
    for key, (kib, max_ok, first_crash) in expected.items():
        cell = cells[key]
        assert (cell["stack_kib"], cell["max_ok_depth"], cell["first_crash_depth"]) == (
            kib, max_ok, first_crash), key
        assert cell["crash_signal"] == 11
        assert cell["crash_shell_code"] == 139
        assert cell["ok_identical_runs"] == 5
        assert cell["crash_identical_runs"] == 5
    main = cells["main_ulimit_512"]
    assert main["stack_kib"] == 512
    assert abs(main["first_crash_depth"] - main["max_ok_depth"]) == 1
    assert main["crash_signal"] == 11
    derived = data["derived"]
    assert derived["bytes_per_level"] == 192.0
    assert derived["reserve_levels"] == 30
    assert derived["safe_stack_for_9997_bytes"] == 1925184
    assert derived["safe_stack_for_9997_kib"] == 1880


def test_stack_singles_and_pure_python():
    data = load("04_stack")
    singles = data["singles"]
    assert singles["thread_1048576_at_9997"]["record"]["signal"] == 11
    assert singles["thread_2097152_at_9996"]["record"]["outcome"] == "ok"
    assert singles["thread_2097152_at_9997"]["record"]["outcome"] == "recursion-error"
    assert singles["main_default_9996"]["record"]["outcome"] == "ok"
    assert singles["main_default_9997"]["record"]["outcome"] == "recursion-error"
    assert singles["main_ulimit_512_at_5000"]["record"]["signal"] == 11
    assert singles["main_ulimit_512_faulthandler"]["record"]["stderr_first"] == (
        "Fatal Python error: Segmentation fault")
    assert singles["thread_65536_faulthandler"]["record"]["stderr_first"] == ""
    for cell in singles.values():
        assert cell["record"]["identical_runs"] == 5
    pure = data["pure_python"]
    assert pure["thread_32768_limit_1000"]["deepest"] == 995
    assert pure["thread_32768_limit_50000"]["deepest"] == 49995
    assert pure["thread_65536_limit_100000"]["deepest"] == 99995
    for cell in pure.values():
        assert cell["signal"] == 0 and cell["returncode"] == 0
        assert cell["identical_runs"] == 5


def test_message_cells():
    data = load("05_messages")
    cells = data["cells"]
    assert data["meta"] == {"cells": 17, "runs_each": 5, "runs_total": 85}
    assert cells["python_call"]["message"] == "maximum recursion depth exceeded"
    assert cells["repr_list_9997"]["message"].endswith("while getting the repr of an object")
    assert cells["str_class_high_limit"]["message"].endswith("while getting the str of an object")
    assert cells["json_decode_array"]["message"].endswith(
        "while decoding a JSON array from a unicode string")
    assert cells["json_decode_object"]["message"].endswith(
        "while decoding a JSON object from a unicode string")
    assert cells["json_encode_list"]["message"].endswith("while encoding a JSON object")
    assert cells["pickle_dumps_list"]["message"].endswith("while pickling an object")
    assert cells["deepcopy_list"]["message"] == "maximum recursion depth exceeded"
    assert cells["compare_default"]["message"] == "maximum recursion depth exceeded"
    assert cells["compare_default"]["failure_depth"] == 1000
    assert cells["compare_default"]["limit"] == 1000
    assert cells["compare_high"]["message"] == "maximum recursion depth exceeded"
    assert cells["compare_high"]["failure_depth"] == 3333
    assert cells["compare_high"]["limit"] == 1000000
    assert cells["getattr_high"]["message"] == "maximum recursion depth exceeded"
    assert cells["getattr_high"]["failure_depth"] == 4999
    assert cells["getattr_high"]["limit"] == 1000000
    assert cells["compare_list_high"]["message"] == (
        "maximum recursion depth exceeded in comparison")
    assert cells["isinstance_meta_high"]["message"] == (
        "maximum recursion depth exceeded in __instancecheck__")
    assert cells["call_object_high"]["message"] == (
        "maximum recursion depth exceeded while calling a Python object")
    assert cells["setlimit_too_low"]["message"] == (
        "cannot set the recursion limit to 1 at the recursion depth 1: the limit is too low")
    assert cells["del_ignored"]["exception_ignored"] is True
    assert cells["del_ignored"]["returncode"] == 0
    assert cells["del_ignored"]["parent_finished"] is True
    assert cells["del_ignored"]["repeated_line"] == "[Previous line repeated 196 more times]"
    assert cells["thread_uncaught"]["stderr_first"] == "Exception in thread probe:"
    assert cells["thread_uncaught"]["returncode"] == 0
    assert cells["thread_uncaught"]["parent_finished"] is True
    for cell in cells.values():
        assert cell["identical_runs"] == 5
    distinct = {cell.get("message") for cell in cells.values() if cell.get("message")}
    assert len(distinct) == 11
    suffix = [cell for cell in cells.values()
              if isinstance(cell.get("message"), str) and " while " in cell["message"]]
    assert len(suffix) == 7
    with_suffix = [cell for cell in cells.values()
                   if isinstance(cell.get("message"), str)
                   and cell["message"].startswith("maximum recursion depth exceeded ")]
    assert len(with_suffix) == 9
    c_call = [cell for cell in cells.values()
              if isinstance(cell.get("message"), str)
              and cell["message"].startswith("maximum recursion depth exceeded ")
              and " while " not in cell["message"]]
    assert len(c_call) == 2


def test_traceback_cells():
    data = load("06_traceback")
    assert data["meta"]["runs_each"] == 5
    uncaught = data["uncaught"]
    assert uncaught["uncaught_100"]["stderr_lines"] == 7
    assert uncaught["uncaught_100"]["repeated_line"] == "[Previous line repeated 96 more times]"
    assert uncaught["uncaught_1000"]["stderr_lines"] == 7
    assert uncaught["uncaught_1000"]["repeated_line"] == "[Previous line repeated 996 more times]"
    assert uncaught["uncaught_5000"]["stderr_lines"] == 6
    assert uncaught["uncaught_5000"]["repeated_line"] == "[Previous line repeated 997 more times]"
    assert uncaught["uncaught_100000"]["repeated_line"] == "[Previous line repeated 997 more times]"
    for cell in uncaught.values():
        assert cell["returncode"] == 1
        assert cell["last_line"] == "RecursionError: maximum recursion depth exceeded"
        assert cell["identical_runs"] == 5
    caught = data["caught"]
    assert caught["caught_1000"]["frames"] == 1000
    assert caught["caught_1000"]["formatted_lines"] == 7
    assert caught["caught_5000"]["frames"] == 5000
    assert caught["caught_5000"]["formatted_lines"] == 7
    assert caught["caught_5000"]["repeated_line"] == "[Previous line repeated 4996 more times]"
    for cell in caught.values():
        assert cell["identical_runs"] == 5


def test_timing_and_budget_records():
    timing = load("07_timing")
    assert timing["meta"]["sessions"] == 5
    assert timing["meta"]["rounds_each"] == 9
    assert timing["meta"]["samples_each"] == 45
    assert timing["meta"]["samples_total"] == 180
    for key, cell in timing["cells"].items():
        assert cell["samples"] == 45
        assert cell["samples"] == len(cell["samples_ms"])
        assert cell["min_ms"] <= cell["median_ms"] <= cell["max_ms"]
        assert cell["median_ms"] > 0
    assert timing["cells"]["hit_1000"]["depths"] == [998]
    assert timing["cells"]["hit_10000"]["depths"] == [9998]
    assert timing["derived"]["frames_between"] == 9000
    assert timing["derived"]["per_python_frame_us"] > 0

    budget = load("08_budget")
    assert budget["meta"]["cells"] == 6
    assert budget["meta"]["sessions"] == 3
    assert budget["meta"]["rounds_each"] == 15
    assert budget["meta"]["batch"] == 200
    assert budget["meta"]["samples_each"] == 45
    assert budget["meta"]["samples_total"] == 270
    for cell in budget["cells"].values():
        assert cell["samples"] == 45
        assert len(cell["samples_us"]) == 45
        assert cell["min_us"] <= cell["median_us"] <= cell["max_us"]
    cells = budget["cells"]
    assert cells["classify_message"]["failure_depth"] is None
    assert cells["classify_raised_1000"]["failure_depth"] == 1000
    assert cells["classify_raised_10000"]["failure_depth"] == 10000
    assert cells["classify_raised_100000"]["failure_depth"] == 100000
    assert cells["classify_raised_1000"]["cause"] == "python-frames"
    assert cells["classify_raised_100000"]["cause"] == "python-frames"
    # classify() walks failure_depth frames only for the raised exceptions: its cost grows
    # with the depth, the message-only path stays under a microsecond.
    assert cells["classify_message"]["median_us"] < 10
    assert (cells["classify_message"]["median_us"] < cells["classify_raised_1000"]["median_us"]
            < cells["classify_raised_10000"]["median_us"]
            < cells["classify_raised_100000"]["median_us"])
    per_frame = ((cells["classify_raised_100000"]["median_us"]
                  - cells["classify_raised_1000"]["median_us"]) / 99000)
    assert 0.02 < per_frame < 0.08


def test_source_and_preexisting_records():
    sources = load("09_sources")
    assert sources["total"] == 38
    assert sources["verified"] == 38
    assert sources["missing"] == []
    assert sources["docs_total"] == 14
    assert sources["source_total"] == 24
    assert all(record["verified"] for record in sources["quotes"] + sources["source_quotes"])

    pre = load("10_preexisting")
    assert pre["total_posts"] >= 89
    assert pre["new_title_chars"] == 75
    assert pre["core_hits"] == []
    assert pre["slug_collision"] is False
    assert pre["title_collision"] is False

    example = load("11_example")
    assert example["plain_exit"] == 0
    assert example["json_exit"] == 0
    assert example["low_headroom_exit"] == 1
    assert example["limit_effect_512k"]["repr_list_depth_estimate"] == 2700
    assert example["limit_effect_512k"]["bounds_c_recursion"] is False
    assert example["limit_effect_2m"]["repr_list_depth_estimate"] == 10892
    assert example["json_report"]["repr_list_depth_estimate"] == 43660
    assert example["low_headroom_json"]["headroom"] == 47
    assert example["json_report"]["python_depth"] == 3
    assert example["json_report"]["failure_depth"] is None
    assert example["explain_python"].startswith("RecursionError [python-frames] python 1000/1000 ")
    assert example["explain_repr"].startswith("RecursionError [repr-call] python 1/1000 ")
    assert example["explain_no_suffix"].startswith(
        "RecursionError [c-call-no-suffix] python 3333/1000000 ")

    quick = load("12_quickfix")
    assert quick["meta"] == {"commands": 5, "runs_each": 5}
    outputs = [row["output_first_line"] for row in quick["commands"]]
    assert outputs[:4] == ["python limit 1000", "8192", "thread stack 0", "8388608"]
    assert "cause: python-frames" in quick["commands"][4]["stdout"]
    assert all(row["status"] == 0 and row["identical_runs"] == 5 for row in quick["commands"])


def test_frame_size_cells_by_call():
    data = load("13_frames")
    assert data["meta"]["calls"] == 5
    assert data["meta"]["stacks_kib"] == [64, 128, 256, 512]
    assert data["meta"]["cells"] == 20
    assert data["meta"]["runs_each"] == 5
    expected = {
        "repr_list": (192, 30, [(64, 311, 312), (128, 653, 654), (256, 1335, 1336),
                                (512, 2701, 2702)]),
        "json_loads_array": (144, 38, [(64, 417, 418), (128, 873, 874), (256, 1783, 1784),
                                       (512, 3603, 3604)]),
        "json_dumps_list": (144, 38, [(64, 417, 418), (128, 872, 873), (256, 1782, 1783),
                                       (512, 3603, 3604)]),
        "pickle_dumps_list": (208, 28, [(64, 287, 288), (128, 602, 603), (256, 1232, 1233),
                                        (512, 2492, 2493)]),
        "custom_repr_node": (656, 9, [(64, 91, 92), (128, 191, 192), (256, 390, 391),
                                      (512, 790, 791)]),
    }
    for call, (bytes_per_level, reserve, stacks) in expected.items():
        cell = data["calls"][call]
        assert cell["bytes_per_level"] == bytes_per_level, call
        assert cell["reserve_levels"] == reserve, call
        assert cell["fit_max_deviation"] <= 1, call
        for kib, ok, crash in stacks:
            row = cell["stacks"][str(kib * 1024)]
            assert (row["max_ok_depth"], row["first_crash_depth"]) == (ok, crash), (call, kib)
            assert row["crash_signal"] == 11
            assert row["crash_shell_code"] == 139
            assert row["ok_identical_runs"] == 5
            assert row["crash_identical_runs"] == 5


def test_faulthandler_altstack_cells():
    data = load("14_faulthandler_stack")
    assert data["meta"]["cells"] == 4
    assert data["meta"]["ss_disable_flag"] == 2
    assert data["meta"]["main_alt_stack_bytes"] > 0
    cells = data["cells"]
    assert cells["main_without_handler"]["query"]["ss_flags"] == 2
    assert cells["main_with_handler"]["query"]["ss_flags"] == 0
    assert cells["main_with_handler"]["query"]["ss_size"] == data["meta"]["main_alt_stack_bytes"]
    worker = cells["worker_with_handler"]
    assert worker["query"]["ss_flags"] == 2
    assert worker["signal"] == 11
    assert worker["stderr_len"] == 0
    control = cells["worker_with_handler_and_altstack"]
    assert control["query"]["ss_flags"] == 0
    assert control["query"]["ss_size"] == data["meta"]["installed_alt_stack_bytes"]
    assert control["signal"] == 11
    assert control["stderr_first"] == "Fatal Python error: Segmentation fault"
    assert control["stderr_has_current_thread"] is True
    for cell in cells.values():
        assert cell["identical_runs"] == 5


def test_ulimit_jitter_cells():
    data = load("15_ulimit_jitter")
    meta = data["meta"]
    assert meta["stack_kb"] == 512
    assert meta["band_runs_per_depth"] == 20
    assert meta["random_offset_bytes"] == 8192
    band = data["band"]
    assert band["depths"] == 27
    assert band["runs"] == 540
    assert band["all_ok_max"] < band["any_ok_max"]
    assert band["any_crash_min"] < band["always_crash_min"]
    assert band["always_crash_min"] - band["all_ok_max"] > 20
    assert all(0 <= row["ok"] <= row["runs"] for row in band["curve"])
    budget = data["gap_budget"]
    assert budget["ok_budget_max"] < budget["crash_budget_min"]
    assert budget["ok_runs"] + budget["crash_runs"] == budget["runs"] == 80
    dist = data["gap_distribution"]
    assert dist["base"]["gap_range"] > 7000
    assert dist["padded"]["gap_min"] > dist["base"]["gap_min"]
    shift = data["environ_shift"]
    assert shift["delta_bytes"] > 4000
    assert abs(shift["shift_levels"] - shift["delta_bytes"] / 192) < 3
    ref = data["kernel_reference"]
    assert any("get_random_u32_below(8192)" in line for line in ref["process.c"]["lines"])
    assert any("arch_align_stack" in line for line in ref["binfmt_elf.c"]["lines"])
    assert all(len(row["sha256"]) == 64 for row in ref.values())


def test_limit_direction_cells():
    data = load("16_limit_direction")
    assert data["meta"] == {"cells": 8, "runs_each": 5, "stack_kb": 512, "runs_total": 40}
    cells = data["cells"]
    assert cells["thread_524288_limit_100_repr_200"]["outcome"] == "ok"
    assert cells["thread_524288_limit_100_repr_2701"]["outcome"] == "ok"
    crash = cells["thread_524288_limit_100_repr_2702"]
    assert crash["outcome"] == "signal"
    assert crash["signal"] == 11 and crash["shell_code"] == 139
    assert cells["thread_524288_limit_100_repr_5000"]["signal"] == 11
    assert cells["thread_524288_limit_90000_repr_2701"]["outcome"] == "ok"
    assert cells["thread_524288_limit_90000_repr_2702"]["signal"] == 11
    low = cells["thread_524288_limit_100_pure"]
    assert low["outcome"] == "recursion-error" and low["deepest"] == 95
    high = cells["thread_524288_limit_90000_pure"]
    assert high["outcome"] == "recursion-error" and high["deepest"] == 89995
    assert high["signal"] == 0
    for cell in cells.values():
        assert cell["identical_runs"] == 5


def test_rlimit_thread_cells():
    data = load("17_rlimit_thread")
    assert data["meta"] == {"stack_kb": 512, "runs_each": 5, "thread_stack_setting": 0}
    boundary = data["boundary"]
    assert boundary["max_ok_depth"] == 2701
    assert boundary["first_crash_depth"] == 2702
    assert boundary["crash_signal"] == 11 and boundary["crash_shell_code"] == 139
    assert boundary["ok_identical_runs"] == 5 and boundary["crash_identical_runs"] == 5
    singles = data["singles"]
    limited = singles["ulimit_512_default_thread_9997"]["record"]
    assert limited["signal"] == 11 and limited["outcome"] == "signal"
    free = singles["no_ulimit_default_thread_9997"]["record"]
    assert free["outcome"] == "recursion-error" and free["signal"] == 0
    assert free["returncode"] == 0
    assert "maximum recursion depth exceeded" in free["stderr_last"]
    for cell in singles.values():
        assert cell["record"]["identical_runs"] == 5


def test_no_suffix_c_limit_cells():
    data = load("18_no_suffix")
    assert data["meta"] == {"cells": 6, "runs_each": 5, "runs_total": 30}
    cells = data["cells"]
    for key in ("lt_limit_20000", "lt_limit_1000000"):
        assert cells[key]["message"] == "maximum recursion depth exceeded"
        assert cells[key]["failure_depth"] == 3333
        assert cells[key]["cause"] == "c-call-no-suffix"
    for key in ("getattr_limit_20000", "getattr_limit_1000000"):
        assert cells[key]["message"] == "maximum recursion depth exceeded"
        assert cells[key]["failure_depth"] == 4999
        assert cells[key]["cause"] == "c-call-no-suffix"
    for key in ("lt_default_1000", "getattr_default_1000"):
        assert cells[key]["message"] == "maximum recursion depth exceeded"
        assert cells[key]["failure_depth"] == 1000
        assert cells[key]["cause"] == "python-frames"
    for cell in cells.values():
        assert cell["identical_runs"] == 5 and cell["returncode"] == 0
    assert data["derived"] == {"lt_c_depth_at_both_limits": True,
                               "getattr_c_depth_at_both_limits": True,
                               "lt_failure_depth": 3333, "getattr_failure_depth": 4999}


def test_sorted_key_stack_cells():
    data = load("19_sorted_key_stack")
    assert data["meta"] == {"cells": 7, "runs_each": 5, "runs_total": 35}
    cells = data["cells"]
    for key in ("main_8m_limit_20000", "main_8m_limit_2000", "thread_2m_limit_1000",
                "thread_2m_limit_500"):
        assert cells[key]["outcome"] == "signal", key
        assert cells[key]["signal"] == 11 and cells[key]["shell_code"] == 139, key
    for key in ("main_8m_limit_1500", "thread_2m_limit_400", "thread_8m_limit_1000"):
        assert cells[key]["outcome"] == "recursion-error", key
        assert cells[key]["signal"] == 0 and cells[key]["returncode"] == 0, key
        assert cells[key]["message"] == "maximum recursion depth exceeded", key
    assert cells["main_8m_limit_20000"]["stack_kib"] == 8192
    assert cells["thread_2m_limit_1000"]["stack_kib"] == 2048
    assert cells["main_8m_limit_2000"]["python_limit"] == 2000
    assert cells["thread_2m_limit_500"]["python_limit"] == 500
    for cell in cells.values():
        assert cell["identical_runs"] == 5
