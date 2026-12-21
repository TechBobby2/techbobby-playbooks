"""The recorded cells: 40 cells, 7 runs each, whose outcomes match the limits they set."""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RESULTS = HERE / "results"

HOST = json.loads((RESULTS / "01_host.json").read_text(encoding="utf-8"))
CELLS_RECORD = json.loads((RESULTS / "02_cells.json").read_text(encoding="utf-8"))
SOURCES = json.loads((RESULTS / "03_sources.json").read_text(encoding="utf-8"))
BASH = json.loads((RESULTS / "04_bash_retry.json").read_text(encoding="utf-8"))
STABILITY = json.loads((RESULTS / "05_stability.json").read_text(encoding="utf-8"))
C = CELLS_RECORD["cells"]

EXPECTED_CREATED = {
    "nproc_default": 253, "nproc_64": 61, "nproc_32": 29, "nproc_8": 5, "nproc_2": 0,
    "nproc_32_stack_64k": 29, "nproc_32_recover1": 29, "nproc_32_recover10": 29,
    "as_64m_stack_8m": 5, "as_128m_stack_8m": 13, "as_256m_stack_8m": 29,
    "as_128m_stack_1m": 108, "as_128m_stack_256k": 253, "as_128m_stack_64k": 253,
    "as_128m_stack_32k": 253, "as_128m_stack_1m_recover1": 108,
    "cost_8m_arena": 10, "cost_1m_arena": 10, "cost_8m_noarena": 10,
    "cost_1m_noarena": 10, "cost_64k_noarena": 10, "control_32_threads": 32,
    "cost_8m_arena2": 10, "as_256m_arena_max2_8m": 21, "as_256m_arena_default_8m": 5,
}


def test_host_numbers_the_article_quotes():
    assert HOST["python"] == "3.12.16"
    assert HOST["kernel"] == "6.12.123-guest-1.2"
    assert HOST["libc"] == "2.41"
    assert HOST["cpus"] == 4
    assert HOST["limits"]["RLIMIT_NPROC"] == {"soft": 256, "hard": 256}
    assert HOST["limits"]["RLIMIT_NOFILE"] == {"soft": 1024, "hard": 4096}
    assert HOST["limits"]["RLIMIT_STACK"]["soft"] == 8388608
    assert HOST["limits"]["RLIMIT_AS"]["soft"] == -1
    assert HOST["sysctls"]["/proc/sys/kernel/threads-max"] == "31382"
    assert HOST["sysctls"]["/proc/sys/kernel/pid_max"] == "32768"
    assert HOST["sysctls"]["/proc/sys/vm/max_map_count"] == "65530"
    assert HOST["sysctls"]["/proc/sys/vm/overcommit_memory"] == "0"
    assert HOST["sysconf"]["SC_THREAD_STACK_MIN"] == 16384
    assert HOST["bash_ulimit"] == ["256", "8192", "1024"]
    assert HOST["uid_threads_idle"] == 2
    assert HOST["cgroup_v2_present"] is False


def test_40_cells_seven_runs_each_280_runs():
    assert CELLS_RECORD["meta"]["runs_each"] == 7
    assert len(C) == 40
    assert CELLS_RECORD["meta"]["cells"] == 40
    assert sum(len(cell["runs"]) for cell in C.values()) == 280


def test_every_cell_but_one_is_stable_and_the_range_cell_is_bimodal():
    unstable = sorted(name for name, cell in C.items() if not cell["summary"]["stable"])
    assert unstable == ["as_arena_default_128m_8m"]
    created = sorted(run["created"] for run in C["as_arena_default_128m_8m"]["runs"])
    assert created == [5, 13, 13, 13, 13, 13, 13]


def test_nproc_cells_fill_to_the_uid_limit_exactly():
    for name, limit in (("nproc_default", 256), ("nproc_64", 64), ("nproc_32", 32),
                        ("nproc_8", 8)):
        run = C[name]["runs"][0]
        assert run["created"] == EXPECTED_CREATED[name]
        assert run["created"] == limit - run["uid_threads_before"]
        assert run["uid_threads_after"] == limit
        assert run["threads_after"] == run["created"] + 1
        assert run["error_type"] == "RuntimeError"
        assert run["error_message"] == "can't start new thread"
    run = C["nproc_2"]["runs"][0]
    assert run["created"] == 0 and run["uid_threads_after"] == run["uid_threads_before"]


def test_a_64k_stack_does_not_get_past_rlimit_nproc():
    run = C["nproc_32_stack_64k"]["runs"][0]
    assert run["created"] == 29
    assert run["uid_threads_after"] == 32


def test_address_space_cells_land_on_the_oracle():
    for name in ("as_64m_stack_8m", "as_128m_stack_8m", "as_256m_stack_8m",
                 "as_128m_stack_1m"):
        run = C[name]["runs"][0]
        limit_kb = C[name]["settings"]["as_limit"] // 1024
        expected = int((limit_kb - run["vmsize_kb_before"]) / run["delta_per_thread_kb"])
        assert run["created"] == expected == EXPECTED_CREATED[name]
        assert run["error_type"] == "RuntimeError"
        assert run["error_message"] == "can't start new thread"
    for name in ("as_128m_stack_256k", "as_128m_stack_64k", "as_128m_stack_32k"):
        run = C[name]["runs"][0]
        assert run["created"] == 253
        assert run["uid_threads_after"] == 256


def test_per_thread_cost_cells():
    expected = {"cost_8m_arena": 73748.0, "cost_1m_arena": 66580.0,
                "cost_8m_noarena": 8212.0, "cost_1m_noarena": 1044.0,
                "cost_64k_noarena": 84.0, "cost_8m_arena2": 14765.6}
    for name, value in expected.items():
        assert C[name]["runs"][0]["delta_per_thread_kb"] == value
    assert C["cost_8m_noarena"]["runs"][0]["maps_per_thread"] == 3.0
    assert C["cost_8m_arena"]["runs"][0]["maps_per_thread"] > 4.0


def test_arena_heap_counts_match_the_hundred_kilobyte_units():
    assert C["cost_8m_arena"]["runs"][0]["arena_heaps_after"] == 10
    assert C["cost_1m_arena"]["runs"][0]["arena_heaps_after"] == 10
    assert C["cost_8m_arena2"]["runs"][0]["arena_heaps_after"] == 1
    for name in ("cost_8m_noarena", "cost_1m_noarena", "cost_64k_noarena"):
        assert C[name]["runs"][0]["arena_heaps_after"] == 0
    assert C["control_32_threads"]["runs"][0]["arena_heaps_after"] == 31
    # The VmSize delta of the 32-thread control is 32 stacks plus 31 x 64 MiB heaps.
    assert C["control_32_threads"]["runs"][0]["delta_kb"] == 32 * 8212 + 31 * 65536
    assert 73748.0 - 8212.0 == 65536
    assert 14765.6 * 10 == 147656 and 147656 - 10 * 8212 == 65536


def test_256mb_arena_max_cells_are_stable_and_ordered():
    assert C["as_256m_stack_8m"]["runs"][0]["created"] == 29
    assert C["as_256m_arena_max2_8m"]["runs"][0]["created"] == 21
    assert C["as_256m_arena_default_8m"]["runs"][0]["created"] == 5
    for name, heaps in (("as_256m_stack_8m", None), ("as_256m_arena_max2_8m", 1),
                        ("as_256m_arena_default_8m", 3)):
        assert C[name]["summary"]["stable"] is True
        if heaps is not None:
            assert C[name]["runs"][0]["arena_heaps_after"] == heaps
            assert all(run["arena_heaps_after"] == heaps for run in C[name]["runs"])


def test_arena_heap_repeats_correlate_with_the_128mb_answer():
    extra = json.loads((RESULTS / "07_arena_heaps.json").read_text(encoding="utf-8"))["summary"]
    assert extra["runs"] == 14
    assert extra["with_heap"] == 1 and extra["without_heap"] == 13
    assert extra["with_heap_created"] == [5] and extra["without_heap_created"] == [13]
    assert extra["heap_delta_kb"] == [106644] and extra["no_heap_delta_kb"] == [106916]
    recorded = C["as_arena_default_128m_8m"]["runs"]
    assert len(recorded) + extra["runs"] == 21
    assert sum(1 for run in recorded if run["created"] == 5) + extra["with_heap"] == 2
    assert sum(1 for run in recorded if run["created"] == 13) + extra["without_heap"] == 19


def test_path_cells_after_the_uid_sits_at_29_threads():
    for name in ("path_fork", "path_subprocess", "path_start_new_thread",
                 "path_pthread_ctypes", "path_threadpool", "path_asyncio_to_thread",
                 "path_asyncio_sleep"):
        assert C[name]["runs"][0]["created"] == 29
        assert C[name]["runs"][0]["error_type"] == "RuntimeError"
    assert C["path_fork"]["runs"][0]["action_error_type"] == "BlockingIOError"
    assert C["path_fork"]["runs"][0]["action_errno"] == 11
    assert C["path_subprocess"]["runs"][0]["action_error_type"] == "BlockingIOError"
    assert C["path_subprocess"]["runs"][0]["action_errno"] == 11
    assert C["path_start_new_thread"]["runs"][0]["action_error_type"] == "RuntimeError"
    assert C["path_pthread_ctypes"]["runs"][0]["pthread_return"] == 11
    assert C["path_threadpool"]["runs"][0]["action_error_type"] == "RuntimeError"
    assert C["path_threadpool"]["runs"][0]["action_error_message"] == "can't start new thread"
    assert C["path_asyncio_to_thread"]["runs"][0]["action_error_type"] == "RuntimeError"
    assert C["path_asyncio_sleep"]["runs"][0]["action"] == "ok"


def test_bash_cells():
    at = C["bash_at_limit"]["runs"][0]
    assert at["bash_limit"] == 4
    assert at["returncode"] == 254
    assert at["stderr_lines"] == 5 and at["retry_lines"] == 4
    assert at["stdout"] == ""
    above = C["bash_above_limit"]["runs"][0]
    assert above["bash_limit"] == 5 and above["returncode"] == 0
    assert above["stderr_lines"] == 0 and above["stdout"] == "after\n"
    last = C["bash_exec_last"]["runs"][0]
    assert last["bash_command"] == "ulimit -u 4; true"
    assert last["returncode"] == 0 and last["stderr_lines"] == 0


def test_bash_retry_gaps_double():
    summary = BASH["summary"]
    assert summary["runs"] == 5
    assert summary["line_counts"] == [5]
    assert summary["returncodes"] == [254]
    assert summary["gaps_ms_median"] == [1000.3, 2000.2, 4000.2, 8000.2]
    assert summary["total_ms"]["median"] == 15003.2


def test_recovery_cells():
    nproc = C["nproc_32_recover10"]["runs"][0]
    assert nproc["freed"] == 10 and nproc["recovered"] == 10
    assert nproc["threads_after_free"] == 20 and nproc["threads_after_recover"] == 30
    single = C["nproc_32_recover1"]["runs"][0]
    assert single["freed"] == 1 and single["recovered"] == 1
    space = C["as_128m_stack_1m_recover1"]["runs"][0]
    assert space["freed"] == 1 and space["recovered"] == 1
    assert space["vmsize_kb_after_free"] == 130176


def test_controls():
    assert C["control_32_threads"]["runs"][0]["created"] == 32
    assert C["control_32_threads"]["runs"][0]["error_type"] is None
    assert C["control_fork"]["runs"][0]["action"] == "ok"
    assert C["control_stack_32k"]["runs"][0]["action"] == "accepted"
    assert C["control_stack_32k"]["runs"][0]["stack_after"] == 32768
    rejected = C["control_stack_16k"]["runs"][0]
    assert rejected["action"] == "rejected"
    assert rejected["action_error_type"] == "ValueError"
    assert rejected["action_error_message"] == "size not valid: 16384 bytes"
    assert C["control_stack_zero"]["runs"][0]["action"] == "accepted"
    assert C["control_stack_zero"]["runs"][0]["stack_after"] == 0


def test_example_record_prints_the_stack_it_priced():
    example = json.loads((RESULTS / "06_example.json").read_text(encoding="utf-8"))
    stack_mb = HOST["limits"]["RLIMIT_STACK"]["soft"] // (1024 * 1024)
    assert f"per thread, {stack_mb} MB stack, no arena: 8212 KiB" in example["stdout"]


def test_stability_probe_reran_six_cells():
    assert STABILITY["summary"]["cells"] == 6
    assert STABILITY["summary"]["total"] == 180
    assert STABILITY["summary"]["stable"] == 6
    assert STABILITY["summary"]["max_created_delta"] == 0


def test_sources_all_verified():
    assert SOURCES["total"] == 19
    assert SOURCES["verified"] == 19
    assert SOURCES["missing"] == []
    keys = {quote["key"] for quote in SOURCES["quotes"]}
    assert keys == {"pthread_eagain", "pthread_stack", "fork_eagain", "setrlimit_nproc",
                    "proc_limits", "threads_max", "pid_max", "max_map_count",
                    "malloc_arenas", "mallopt_arena_max", "mallopt_arena_test",
                    "mallopt_arena_env", "glibc_narenas_macro", "glibc_heap_max",
                    "glibc_threshold_max", "glibc_arena_limit", "glibc_arena_fallback",
                    "linux_fork_nproc", "linux_ucounts_check"}
