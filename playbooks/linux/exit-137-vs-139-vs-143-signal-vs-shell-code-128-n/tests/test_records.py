import json
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"


def load(name):
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def test_host_record():
    host = load("01_host.json")
    assert host["rlimit_core_soft"] == 0
    assert host["rlimit_core_hard"] == 0
    assert host["core_pattern"] == "core"
    assert host["dmesg_restrict"] == "1"
    assert host["sys_fs_cgroup_exists"] is False
    assert host["cgroup2_mounted"] is False
    assert host["dmesg_exit"] == 1
    assert host["shell"] == "/bin/dash"
    assert host["timeout_path"] == "/usr/bin/timeout"
    assert host["page_size"] in (4096, 65536)


def test_user_namespace_record():
    namespaces = load("01_host.json")["user_namespace"]
    assert namespaces["command"] == "unshare -Ur true"
    assert namespaces["returncode"] != 0
    assert "Operation not permitted" in namespaces["stderr"]


def test_shellmap_every_case_consistent():
    record = load("02_shellmap.json")
    assert record["runs_each"] == 5
    expected = {
        "exit256": (0, 0, "exit", None),
        "exit257": (1, 1, "exit", None),
        "exit0": (0, 0, "exit", None),
        "exit1": (1, 1, "exit", None),
        "exit137": (137, 137, "exit", None),
        "sigkill": (-9, 137, "signal", 9),
        "sigterm": (-15, 143, "signal", 15),
        "sigterm_exit0": (0, 0, "exit", None),
        "sigterm_exit143": (143, 143, "exit", None),
        "sigint": (-2, 130, "signal", 2),
        "sigquit": (-3, 131, "signal", 3),
        "sigabrt": (-6, 134, "signal", 6),
        "sigsegv": (-11, 139, "signal", 11),
    }
    assert set(record["cases"]) == set(expected)
    for name, (rc, shell, kind, signum) in expected.items():
        case = record["cases"][name]
        assert case["consistent"] is True, name
        assert case["popen_returncode"] == rc, name
        assert case["shell_code"] == shell, name
        assert case["raw_kind"] == kind, name
        assert case["raw_signal"] == signum, name
        if signum is None:
            assert case["raw_exit_code"] == rc, name
            assert case["raw_exitcode_api"] == rc, name
            assert case["raw_status"] == rc << 8, name
            assert case["system_status"] == rc << 8, name
        else:
            assert case["raw_status"] == signum, name
            assert case["raw_exitcode_api"] == rc, name
            assert case["raw_core_dumped"] is False, name
            assert case["system_status"] == (shell << 8), name
            assert case["system_decoded"] == shell, name
    # The 8-bit field: 256 wraps to 0, 257 to 1, and neither is a signal.
    assert record["cases"]["exit256"]["raw_status"] == 0
    assert record["cases"]["exit257"]["raw_status"] == 1 << 8
    # Every row was read through bash as well, and the two shells agreed on the code.
    for name, case in record["cases"].items():
        assert case["bash_code"] == case["shell_code"], name
    assert record["cases"]["sigkill"]["shell_stderr"] == "Killed"
    assert record["cases"]["sigsegv"]["shell_stderr"] == "Segmentation fault"
    assert record["cases"]["sigquit"]["shell_stderr"] == "Quit"
    assert record["cases"]["sigabrt"]["shell_stderr"] == "Aborted"
    assert record["cases"]["sigterm"]["shell_stderr"] == "Terminated"
    assert record["naming"]["9"] == {"strsignal": "Killed", "name": "SIGKILL"}
    assert record["naming"]["11"]["name"] == "SIGSEGV"
    assert record["cases"]["sigint"]["stderr_lines"] > 0
    assert record["cases"]["sigsegv"]["stderr_lines"] == 0
    assert record["cases"]["exit137"]["stderr_lines"] == 0


def test_shell_exec_path_record():
    record = load("02_shellmap.json")
    execs = record["shell_exec"]
    assert record["cases"]["sigkill"]["system_status"] == 137 << 8
    assert execs["sh_single"]["status"] == 137 << 8
    assert execs["sh_single"]["kind"] == "exit"
    assert execs["bash_single"]["status"] == 9
    assert execs["bash_single"]["kind"] == "signal"
    assert execs["bash_single"]["stderr"] == ""
    assert execs["sh_two_commands"]["status"] == 0
    assert execs["bash_two_commands"]["status"] == 0
    assert all(case["consistent"] for case in execs.values())


def test_sigkill_record():
    record = load("03_kill.json")
    kill = record["sigkill"]
    assert record["runs_each"] == 5
    assert kill["all_ready"] is True
    assert kill["returncodes"] == [-9]
    assert kill["signal_to_reap_ms"]["n"] == 5
    assert kill["signal_to_reap_ms"]["median"] < 10
    assert kill["vm_rss_kb"]["median"] > 0
    assert kill["vm_hwm_kb"]["median"] >= kill["vm_rss_kb"]["median"]
    assert kill["stderr_lines"] == 0
    assert "OSError 22" in record["install_sigkill"]["stdout"]


def test_exit137_lookalike_record():
    look = load("03_kill.json")["exit137_lookalike"]
    assert look["popen_returncodes"] == [137]
    assert look["raw_statuses"] == [137 << 8]
    assert look["raw_exit_codes"] == [137]
    assert look["raw_signals"] == ["None"]
    assert look["shell_codes"] == [137]


def test_rlimit_as_record():
    rlimit = load("03_kill.json")["rlimit_as"]
    assert rlimit["limit_bytes"] == 256 * 1024 * 1024
    assert rlimit["chunk_bytes"] == 16 * 1024 * 1024
    assert rlimit["chunks"]["median"] == 15
    assert rlimit["chunks"]["n"] == 5
    assert rlimit["allocated_bytes"]["median"] == 15 * 16 * 1024 * 1024
    assert rlimit["returncodes"] == [1]
    assert rlimit["vm_hwm_kb"]["median"] >= rlimit["allocated_bytes"]["median"] // 1024
    assert rlimit["vm_hwm_kb"]["max"] <= 260 * 1024
    assert rlimit["stderr_lines"] == [0]


def test_cgroup_facts():
    cgroup = load("03_kill.json")["cgroup"]
    assert cgroup["sys_fs_cgroup_exists"] is False
    assert "FileNotFoundError" in cgroup["memory_max_read"]
    assert "FileNotFoundError" in cgroup["memory_events_read"]
    assert cgroup["vmstat_oom_kill_at_end"]["oom_kill"] == 0
    assert cgroup["dmesg_restrict"] == "1"
    assert cgroup["dev_kmsg_exists"] is False
    assert cgroup["dmesg_exit"] == 1


def test_sigterm_record():
    record = load("04_term.json")
    assert record["runs_each"] == 5
    cases = record["cases"]
    assert cases["default"]["returncodes"] == [-15]
    assert cases["handler_exit0"]["returncodes"] == [0]
    assert cases["handler_exit143"]["returncodes"] == [143]
    assert cases["handler_cleanup"]["returncodes"] == [0]
    assert cases["ignored"]["returncodes"] == [-9]
    assert cases["ignored"]["all_survived_term"] is True
    assert cases["handler_cleanup"]["signal_to_reap_ms"]["median"] >= 55
    assert cases["default"]["signal_to_reap_ms"]["median"] < 5
    assert cases["ignored"]["signal_to_reap_ms"]["median"] >= 195
    for case in cases.values():
        assert case["signal_to_reap_ms"]["n"] == 5


def test_timeout_record():
    record = load("05_timeout.json")
    assert record["runs_each"] == 5
    cases = record["cases"]
    expected = {"term_124": 124, "term_preserve_143": 143, "kill_137": 137,
                "kill_after_137": 137, "handler0_124": 124, "handler0_preserve_0": 0}
    for name, code in expected.items():
        assert cases[name]["returncodes"] == [code], name
        assert cases[name]["elapsed_ms"]["n"] == 5
    for name in ("term_124", "term_preserve_143", "kill_137", "handler0_124",
                 "handler0_preserve_0"):
        assert 190 <= cases[name]["elapsed_ms"]["median"] <= 230, name
    assert cases["kill_after_137"]["elapsed_ms"]["median"] >= 380
    assert "Killed" in cases["kill_after_137"]["stderr_first"]


def test_timeout_lands_on_its_own_group():
    """Without --foreground, timeout signs its own process group; with it, the command dies alone."""
    record = load("05_timeout.json")
    direct = record["direct"]
    assert direct["kill_direct"]["returncodes"] == [-9]
    assert direct["kill_foreground"]["returncodes"] == [137]
    assert direct["term_direct"]["returncodes"] == [124]
    group = record["process_group"]
    assert group["without_foreground"]["own_group"] is True
    assert group["without_foreground"]["child_in_that_group"] is True
    assert group["with_foreground"]["own_group"] is False


def test_segv_record():
    record = load("06_segv.json")
    assert record["runs_each"] == 5
    with_fh = record["with_faulthandler"]
    plain = record["without_faulthandler"]
    assert with_fh["returncodes"] == [-11]
    assert plain["returncodes"] == [-11]
    assert with_fh["stderr_lines"] == [5]
    assert plain["stderr_lines"] == [0]
    assert with_fh["stderr_head"][0] == "Fatal Python error: Segmentation fault"
    assert with_fh["trigger_to_reap_ms"]["median"] < 10
    assert plain["trigger_to_reap_ms"]["median"] < 10
    assert record["core_files_after"] == []
    for name, signum in (("sigsegv", 11), ("sigquit", 3), ("sigabrt", 6)):
        cell = record["raw_signals"][name]
        assert cell["statuses"] == [signum], name
        assert cell["signals"] == [signum], name
        assert cell["core_dumped"] == [False], name
    assert "ValueError" in record["raise_core_limit"]["stdout"]
    assert record["sh_ulimit_c"]["returncode"] == 2
    assert record["core_pattern"] == "core"
    assert record["dmesg_exit"] == 1


def test_sources_record():
    sources = load("07_sources.json")
    assert sources["checked"] == len(sources["quotes"]) == 20
    for key, quote in sources["quotes"].items():
        assert quote["verified"] is True, key
        assert quote["kind"] == "documentation"
        if quote["file"].endswith(".rst"):
            assert quote["line"] > 0, key
        else:
            assert quote["offset"] >= 0, key


@pytest.mark.parametrize("name", ["02_shellmap.json", "03_kill.json", "04_term.json",
                                  "05_timeout.json", "06_segv.json"])
def test_runs_are_five_each(name):
    record = load(name)
    assert record["runs_each"] == 5
