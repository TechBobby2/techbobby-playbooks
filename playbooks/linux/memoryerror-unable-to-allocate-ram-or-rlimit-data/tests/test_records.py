"""The JSON every probe wrote: counts, messages and the relations the article quotes."""
from __future__ import annotations

import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
CEILING = json.loads((RESULTS / "02_ceiling.json").read_text(encoding="utf-8"))
MESSAGES = json.loads((RESULTS / "03_messages.json").read_text(encoding="utf-8"))
BOUNDARY = json.loads((RESULTS / "04_boundary.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "06_sources.json").read_text(encoding="utf-8"))
MODULE = json.loads((RESULTS / "07_module.json").read_text(encoding="utf-8"))
QUICKFIX = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
SNIPPETS = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
TIMING = json.loads((RESULTS / "12_timing.json").read_text(encoding="utf-8"))


def test_host_record():
    assert HOST["python"] == "3.12.16"
    assert HOST["kernel"] == "6.12.123-guest-1.2"
    assert HOST["numpy"]["version"] == "2.5.4"
    assert HOST["uid"] == 1000 and HOST["machine"] == "x86_64"
    assert HOST["rlimits"]["RLIMIT_DATA"] == {"soft": 2147483648, "hard": 2147483648,
                                             "infinite": False, "mib": 2048}
    assert HOST["rlimits"]["RLIMIT_AS"]["infinite"] is True
    assert HOST["rlimits"]["RLIMIT_RSS"]["infinite"] is True
    assert HOST["sysctl"]["overcommit_memory"] == "0"
    assert HOST["sysctl"]["overcommit_ratio"] == "50"
    assert HOST["cgroup"]["memory_max_present"] is False
    numpy = HOST["numpy"]
    assert numpy["array_memory_error_qualname"] == "_ArrayMemoryError"
    assert numpy["array_memory_error_name"] == "MemoryError"
    assert numpy["array_memory_error_module"] == "numpy._core._exceptions"
    assert numpy["array_memory_error_is_memory_error"] is True
    assert numpy["array_memory_error_is_builtin"] is False
    sample = HOST["sample"]
    assert sample["class"] == "MemoryError" and sample["qualname"] == "_ArrayMemoryError"
    assert sample["message"] == ("Unable to allocate 74.5 GiB for an array with shape "
                                 "(100000, 100000) and data type float64")
    assert sample["total_size"] == 80000000000 and sample["args_len"] == 2
    assert HOST["exceptions"]["empty_message"] == "''"
    assert HOST["baseline"]["before"]["VmData"] == 4
    assert HOST["baseline"]["after"]["VmData"] == 166


def test_ceiling_record():
    meta = CEILING["meta"]
    assert meta == {"profiles": 6, "allocators": 4, "cells": 24, "runs_each": 5,
                    "host_data_mib": 2048}
    cells = CEILING["cells"]
    expected = {
        "inherit.bytearray": 2042, "inherit.list_zeros": 2042, "inherit.numpy_zeros": 1881,
        "inherit.mmap_private": 2042, "data_1024.bytearray": 1018,
        "data_1024.numpy_zeros": 857, "data_512.bytearray": 506,
        "data_512.numpy_zeros": 345, "data_256.bytearray": 250,
        "data_256.numpy_zeros": 89, "as_1024.bytearray": 1008,
        "as_1024.numpy_zeros": 806, "as_512.bytearray": 496, "as_512.numpy_zeros": 294,
    }
    for key, value in expected.items():
        assert cells[key]["ceiling_mib"] == value, key
    for key, cell in cells.items():
        assert cell["identical_runs"] == 5, key
        assert cell["ceiling_mib_runs"] == [cell["ceiling_mib"]] * 5, key
        assert cell["first_failure_mib"] == cell["ceiling_mib"] + 1, key
    assert cells["inherit.bytearray"]["first_failure_class"] == "MemoryError"
    assert cells["inherit.bytearray"]["first_failure_module"] == "builtins"
    assert cells["inherit.numpy_zeros"]["first_failure_module"] == "numpy._core._exceptions"
    assert cells["inherit.numpy_zeros"]["first_failure_message"] == (
        "Unable to allocate 1.84 GiB for an array with shape (246677504,) and data type "
        "float64")
    assert cells["inherit.mmap_private"]["first_failure_class"] == "OSError"
    assert cells["inherit.mmap_private"]["first_failure_errno"] == 12
    for profile in ("inherit", "data_1024", "data_512", "data_256"):
        base = cells[f"{profile}.bytearray"]["ceiling_mib"]
        assert base - cells[f"{profile}.numpy_zeros"]["ceiling_mib"] == 161, profile
        assert cells[f"{profile}.mmap_private"]["ceiling_mib"] == base, profile
    for profile in ("as_1024", "as_512"):
        base = cells[f"{profile}.bytearray"]["ceiling_mib"]
        assert base - cells[f"{profile}.numpy_zeros"]["ceiling_mib"] == 202, profile
    assert cells["inherit.numpy_zeros"]["baseline_vmdata_mib"] == 5
    assert cells["inherit.numpy_zeros"]["after_import_vmdata_mib"] == 166
    assert cells["as_512.numpy_zeros"]["after_import_vmsize_mib"] == 217


def test_boundary_record():
    assert BOUNDARY["meta"] == {"cells": 15, "runs_each": 5}
    cells = BOUNDARY["cells"]
    for name, cell in cells.items():
        assert cell["runs"] == 5 and cell["identical_runs"] >= 4, name
    assert cells["host_zeros_1gib"]["outcome"] == "ok"
    assert cells["host_zeros_1gib"]["moment_vmdata_mib"] == 1192
    assert cells["host_zeros_1gib"]["moment_vmrss_mib"] == 24
    assert cells["host_zeros_1gib_touched"]["moment_vmrss_mib"] == 1048
    assert cells["host_zeros_1gib_touched"]["moment_vmdata_mib"] == 1192
    assert cells["host_bytearray_3gib"]["outcome"] == "MemoryError"
    assert cells["host_bytearray_3gib"]["module"] == "builtins"
    assert cells["host_as_4g_2g5_bytearray"]["outcome"] == "MemoryError"
    assert cells["rss_64m_bytearray_512m_touched"]["outcome"] == "ok"
    assert cells["rss_64m_bytearray_512m_touched"]["moment_vmrss_mib"] == 521
    assert cells["rss_64m_bytearray_512m_touched"]["rss_limit_mib"] == 64
    assert cells["data_512_mmap_shared_512m"]["outcome"] == "ok"
    shared = cells["data_512_mmap_shared_512m"]
    assert shared["identical_runs"] == 4
    assert shared["diff_fields"] == ["base", "vmrss_delta_mib"]
    assert shared["varying_runs"] == {"vmrss_delta_mib": [1, 1, 1, 1, 0]}
    assert shared["moment_vmrss_mib"] == 9 and shared["moment_vmdata_mib"] == 6
    assert cells["data_512_mmap_private_512m"]["outcome"] == "OSError"
    assert cells["data_512_mmap_private_512m"]["errno"] == 12
    assert cells["data_512_mmap_private_256m"]["outcome"] == "ok"
    assert cells["data_512_mmap_private_256m"]["moment_vmdata_mib"] == 262
    assert cells["host_float64_2gib_ones"]["outcome"] == "MemoryError"
    assert cells["host_float64_2gib_ones"]["message"] == (
        "Unable to allocate 2.00 GiB for an array with shape (16384, 16384) and data type "
        "float64")
    assert cells["host_float32_1gib_ones"]["outcome"] == "ok"
    assert cells["host_float32_1gib_ones"]["moment_vmrss_mib"] == 1048
    assert cells["data_512_zeros_20m"]["outcome"] == "ok"
    assert cells["data_512_np_zeros_400m"]["outcome"] == "MemoryError"
    assert cells["as_512_np_zeros_400m"]["outcome"] == "MemoryError"
    assert cells["data_512_np_zeros_300m"]["outcome"] == "ok"
    assert cells["data_512_np_zeros_300m"]["moment_vmdata_mib"] == 468
    assert cells["as_512_np_zeros_300m"]["outcome"] == "MemoryError"
    assert cells["as_512_np_zeros_300m"]["message"] == (
        "Unable to allocate 300. MiB for an array with shape (39321600,) and data type "
        "float64")


def test_message_record():
    assert MESSAGES["meta"] == {"auto_cases": 16, "raised_cases": 9, "runs_each": 5,
                                "numpy": "2.5.4"}
    auto = MESSAGES["auto"]
    assert len(auto) == 16
    for key, row in auto.items():
        assert row["size_to_string_matches"] is True, key
        assert row["estimate_matches"] is True, key
        assert row["size_round_trips"] is True, key
    assert auto["huge_2d_f64"]["message"] == (
        "Unable to allocate 74.5 GiB for an array with shape (100000, 100000) and data type "
        "float64")
    assert auto["dot_mib_153"]["size_string"] == "153. MiB"
    assert auto["dot_mib_999"]["size_string"] == "999. MiB"
    assert auto["one_kib_u8"]["size_string"] == "1.00 KiB"
    assert auto["one_kib_f64"]["size_string"] == "8.00 KiB"
    assert auto["two_kib_f16"]["size_string"] == "1.95 KiB"
    raised = MESSAGES["raised"]
    assert all(row["identical_runs"] == 5 for row in raised.values())
    assert raised["np_zeros_2gib"]["class"] == "MemoryError"
    assert raised["np_zeros_2gib"]["qualname"] == "_ArrayMemoryError"
    assert raised["np_zeros_2gib"]["module"] == "numpy._core._exceptions"
    assert raised["np_zeros_2gib"]["args_len"] == 2
    assert raised["np_ones_2gib"]["message"] == raised["np_zeros_2gib"]["message"]
    assert raised["np_empty_2gib"]["message"] == raised["np_zeros_2gib"]["message"]
    for key in ("builtin_bytes_3gib", "builtin_bytearray_3gib", "builtin_list_3gib",
                "builtin_str_3gib"):
        assert raised[key]["class"] == "MemoryError" and raised[key]["module"] == "builtins"
        assert raised[key]["message_length"] == 0 and raised[key]["args_len"] == 0
    assert raised["mmap_private_3gib"]["class"] == "OSError"
    assert raised["mmap_private_3gib"]["errno"] == 12
    assert raised["mmap_private_3gib"]["message"] == "[Errno 12] Cannot allocate memory"
    assert raised["mmap_shared_3gib"]["ok"] is True


def test_timing_record():
    assert TIMING["meta"] == {"cells": 6, "sessions": 5, "runs_each": 5, "rounds_each": 1,
                              "runs_total": 150, "size_mib": 256}
    cells = TIMING["cells"]
    for name, cell in cells.items():
        assert cell["runs"] == 25 and cell["min_ms"] <= cell["median_ms"] <= cell["max_ms"]
    assert cells["np_zeros_74gib_fail"]["median_us"] < 10
    assert cells["np_zeros_256mib"]["median_ms"] < 1
    assert cells["np_ones_256mib"]["median_ms"] > cells["np_zeros_256mib"]["median_ms"] * 100
    assert cells["np_zeros_256mib_fill"]["median_ms"] > 10
    assert cells["mmap_private_256mib"]["median_ms"] < 1
    assert cells["bytearray_256mib"]["median_ms"] > cells["np_ones_256mib"]["median_ms"]


def test_sources_and_module_records():
    assert SOURCES["total"] == 32 and SOURCES["verified"] == 32
    assert SOURCES["docs_total"] == 17 and SOURCES["source_total"] == 15
    assert SOURCES["missing"] == []
    assert MODULE["constants"] == {"kinds": 5, "gates": 5, "samples": 4, "units": 7,
                                   "dtypes": 16}
    assert len(MODULE["constants_lists"]["dtypes"]) == 16
    assert "float128" in MODULE["constants_lists"]["dtypes"]
    assert "object" in MODULE["constants_lists"]["dtypes"]
    assert "not a numpy MemoryError message" in MODULE["bad_text_error"]
    edge = MODULE["edge_cases"]
    assert edge["negative_shape"]["raised"] == "ValueError"
    assert edge["bool_shape"]["raised"] == "ValueError"
    assert edge["empty_shape"]["raised"] == "ValueError"
    assert edge["empty_text"]["raised"] == "ValueError"
    assert edge["unknown_dtype"]["raised"] == "ValueError"
    assert "int128" in edge["unknown_dtype"]["message"]
    assert edge["float128_dtype"]["raised"] is None
    assert edge["float128_dtype"]["nbytes"] == 16_000_000
    assert edge["object_dtype"]["raised"] is None
    assert edge["object_dtype"]["nbytes"] == 8_000_000
    assert edge["complex64_dtype"]["gate"] == "chunk-or-memmap"
    assert edge["two_messages"]["message"] == "2 numpy messages in one text; pass a single line"
    assert edge["zero_shape"]["nbytes"] == 0 and edge["zero_shape"]["gate"] == "below-ceiling"
    assert edge["traceback_prefix"]["shape"] == [16384, 16384]
    assert edge["traceback_prefix"]["gate"] == "chunk-or-memmap"
    assert MODULE["classification"] == {"empty": "other", "memoryerror": "builtin",
                                         "exit_137": "killed", "errno_12": "os-enomem",
                                         "numpy": "numpy-array"}
    assert MODULE["roundtrip_all"] is True and len(MODULE["roundtrip"]) == 16
    gates = {name: record["gate"] for name, record in MODULE["explains"].items()}
    assert gates == {
        "two_gib_at_1881": "halve-dtype", "two_gib_at_345": "chunk-or-memmap",
        "two_gib_no_ceiling": "set-ceiling", "eight_mib_at_1881": "below-ceiling",
        "huge_at_1881": "chunk-or-memmap", "huge_at_345": "chunk-or-memmap",
        "builtin_empty": "set-ceiling", "os_enomem": "not-a-memory-error",
        "killed_137": "not-a-memory-error", "other": "not-a-memory-error",
    }
    kinds = {name: record["kind"] for name, record in MODULE["explains"].items()}
    assert kinds == {
        "two_gib_at_1881": "numpy-array", "two_gib_at_345": "numpy-array",
        "two_gib_no_ceiling": "numpy-array", "eight_mib_at_1881": "numpy-array",
        "huge_at_1881": "numpy-array", "huge_at_345": "numpy-array",
        "builtin_empty": "builtin", "os_enomem": "os-enomem", "killed_137": "killed",
        "other": "other",
    }
    assert MODULE["cli"]["plain"]["returncode"] == 0
    assert len(MODULE["cli"]["plain"]["stdout"].splitlines()) == 4
    assert MODULE["cli"]["plain"]["stdout"].splitlines()[0].startswith(
        "numpy-array: gate halve-dtype - ")
    assert '"gate": "chunk-or-memmap"' in MODULE["cli"]["json"]["stdout"]
    assert MODULE["cli"]["bad"]["returncode"] == 2
    assert "not a shape tuple" in MODULE["cli"]["bad"]["stderr"]


def test_import_maps_and_float32_records():
    maps = json.loads((RESULTS / "14_import_maps.json").read_text(encoding="utf-8"))
    assert maps["meta"] == {"settings": 3, "runs_each": 5, "cell": "data_512.numpy_zeros",
                            "cpus": 4}
    settings = maps["settings"]
    assert set(settings) == {"default", "threads_1", "threads_4"}
    default = settings["default"]
    assert default["before"] == {"VmSize": 15, "VmRSS": 10, "VmData": 5}
    assert default["after"]["VmData"] == 166 and default["after"]["VmSize"] == 217
    assert default["maps_before"] == 44 and default["maps_after"] == 158
    assert default["big_anon"][0]["kb"] == 131072
    assert [row["ceiling_mib"] for row in default["data_512_ceiling"]] == [345] * 5
    threads_1 = settings["threads_1"]
    assert threads_1["after"]["VmData"] == 46 and threads_1["after"]["VmSize"] == 97
    assert threads_1["big_anon"] == []
    assert [row["ceiling_mib"] for row in threads_1["data_512_ceiling"]] == [465] * 5
    assert [row["ceiling_mib"] for row in settings["threads_4"]["data_512_ceiling"]] == [345] * 5
    assert max(g["delta_kb"] for g in default["growth"]) == 161100

    fork = json.loads((RESULTS / "16_fork_delta.json").read_text(encoding="utf-8"))
    assert fork["meta"] == {"cells": 2, "runs_each": 5}
    zeros = fork["cells"]["host_zeros_1gib"]
    assert zeros["pytest"] == {"outcome": "ok", "vmrss_mib": 32, "vmdata_mib": 1200,
                              "vmsize_mib": 1253}
    assert zeros["clean"]["moment_vmrss_mib"] == 24 and zeros["delta_vmrss_mib"] == 8
    assert zeros["delta_vmdata_mib"] == 8 and zeros["delta_vmsize_mib"] == 10
    rss = fork["cells"]["rss_64m_bytearray_512m_touched"]
    assert rss["pytest"]["vmrss_mib"] == 531 and rss["clean"]["moment_vmrss_mib"] == 521
    assert rss["delta_vmsize_mib"] == 12

    f32 = json.loads((RESULTS / "15_float32.json").read_text(encoding="utf-8"))
    assert f32["float32"]["nmant"] == 23 and f32["float32"]["precision_digits"] == 6
    assert f32["float32"]["exact_integer_max"] == 16777216
    assert f32["examples"]["int_16777217"]["stored"] == 16777216
    assert f32["examples"]["int_100000001"]["stored"] == 100000000
    assert f32["examples"]["one_plus_half_ulp"]["float32"] == 1.0
    assert f32["array"] == {"shape": [16384, 16384], "float64_bytes": 2147483648,
                            "float32_bytes": 1073741824}


def test_overcommit_record():
    overcommit = json.loads((RESULTS / "18_overcommit.json").read_text(encoding="utf-8"))
    assert overcommit["meta"] == {"runs_each": 5, "request_mib": 2042, "next_mib": 2043,
                                   "limit_mib": 2048}
    info = overcommit["meminfo"]
    assert info["MemTotal"] == 3929 and info["SwapTotal"] == 0
    assert info["CommitLimit"] == 1964
    assert overcommit["sysctl"]["overcommit_memory"] == "0"
    assert overcommit["sysctl"]["overcommit_ratio"] == "50"
    assert overcommit["formula"]["commit_limit_from_ratio_mib"] == 1964
    assert overcommit["formula"]["commit_limit_matches_proc"] is True
    assert overcommit["formula"]["mem_plus_swap_mib"] == 3929
    assert overcommit["at_ceiling_succeeded_runs"] == 5
    assert overcommit["next_failed_runs"] == 5 and overcommit["identical_runs"] == 5
    assert all(row["at_ceiling_ok"] and not row["next_ok"] for row in overcommit["trials"])
    assert all(row["next_class"] == "MemoryError" for row in overcommit["trials"])
    assert overcommit["request_above_commit_limit"] is True
    assert overcommit["request_below_mem_plus_swap"] is True
    assert overcommit["commit_limit_not_enforced_in_mode"] is True


def test_quickfix_snippets():
    assert QUICKFIX["meta"] == {"commands": 5, "runs_each": 5}
    assert all(row["identical_runs"] == 5 for row in QUICKFIX["commands"])
    assert QUICKFIX["commands"][0]["output_first_line"] == "3.12.16 2.5.4"
    assert QUICKFIX["commands"][1]["status"] == 1
    assert QUICKFIX["commands"][1]["stderr_last"].startswith(
        "numpy._core._exceptions._ArrayMemoryError: Unable to allocate 2.00 GiB")
    assert QUICKFIX["commands"][2]["status"] == 0
    assert QUICKFIX["commands"][2]["stdout"] == "1073741824 float32 1.0"
    assert SNIPPETS["meta"]["diff_lines"] == [5]
    assert SNIPPETS["meta"]["total_lines"] == 8
    assert SNIPPETS["files"]["before"]["identical_runs"] == 5
    assert SNIPPETS["files"]["after"]["identical_runs"] == 5
    assert SNIPPETS["files"]["before"]["returncode"] == 1
    assert SNIPPETS["files"]["after"]["returncode"] == 0
    assert SNIPPETS["files"]["after"]["stdout"] == "1073741824 float32 1.0"


def test_dtype_checks_and_limits_check_record():
    checks = json.loads((RESULTS / "17_checks.json").read_text(encoding="utf-8"))
    assert checks["meta"]["runs_each"] == 5
    assert checks["dtypes"]["memscope_count"] == 16 and checks["dtypes"]["names_match"] is True
    assert checks["dtypes"]["longdouble_name"] == "float128"
    assert checks["dtypes"]["longdouble_itemsize"] == 16
    assert checks["dtypes"]["object_itemsize"] == 8 == checks["dtypes"]["pointer_bits"] // 8
    for name in ("float128", "object"):
        row = checks["messages"][name]
        assert row["parsed_nbytes"] == row["nbytes"] and row["estimate_matches"] is True
        assert row["round_trip"] is True and row["memscope_size_string"] == row["size_string"]
    gates = {name: row["gate"] for name, row in checks["gates"].items()}
    assert all(row["matches"] for row in checks["gates"].values())
    assert gates["complex64"] == "chunk-or-memmap" and gates["complex128"] == "halve-dtype"
    assert gates["float128"] == "halve-dtype" and gates["object"] == "chunk-or-memmap"
    assert gates["float16"] == "chunk-or-memmap" and gates["bool"] == "chunk-or-memmap"
    assert gates["float64"] == "halve-dtype" and gates["int64"] == "halve-dtype"
    assert checks["explains"]["complex64"]["gate"] == "chunk-or-memmap"
    assert checks["explains"]["complex128"]["gate"] == "halve-dtype"
    collision = checks["collision"]
    assert collision["first"]["nbytes"] == 160_000_000
    assert collision["second"]["nbytes"] == 160_400_000
    assert collision["first"]["size_string"] == collision["second"]["size_string"] == "153. MiB"
    assert collision["same_string"] is True and collision["same_memscope_string"] is True
    limits = checks["limits_check"]
    assert limits["runs"] == 5 and limits["identical_runs"] == 5
    assert limits["commands"] == ["grep -E 'Max data|Max address' /proc/PID/limits",
                                  "grep -E 'VmData|VmSize' /proc/PID/status"]
    assert limits["limits_lines"][0].startswith("Max data size")
    assert limits["limits_lines"][1].startswith("Max address space")
    assert limits["status_lines"][0].startswith("VmSize:")
    assert limits["status_lines"][1].startswith("VmData:")
    assert limits["status_codes"] == [0, 0]
