"""The recorded results agree with each other: the fifteen fixtures, both probes and the module."""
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
    assert host["euid"] != 0


def test_cases_all_identical():
    record = load("02_cases")
    meta = record["meta"]
    assert meta["cases"] == 15 and meta["runs_each"] == 5 and meta["total_runs"] == 75
    assert meta["summary"]["identical_all"] == 15
    for name, row in record["cases"].items():
        assert row["identical_runs"] == 5, name
        assert row["raised"] is True, name


def test_case_counts_and_shapes():
    cases = load("02_cases")["cases"]
    assert sum(1 for row in cases.values() if row["errno"] == 2) == 14
    assert sum(1 for row in cases.values() if row["errno"] == 20) == 1
    assert sum(1 for row in cases.values() if row["lexists"] is True) == 4
    assert sum(1 for row in cases.values() if row["filename"] is None) == 1
    assert sum(1 for row in cases.values() if row["filename"] == "") == 1


def test_individual_fixture_facts():
    cases = load("02_cases")["cases"]
    assert cases["missing_file"]["filename"] == "missing.txt"
    assert cases["missing_parent"]["filename"] == "out/a.txt"
    assert cases["broken_symlink"]["lexists"] is True and cases["broken_symlink"]["exists"] is False
    assert cases["tilde_path"]["filename"] == "~/data.txt"
    assert cases["trailing_newline"]["filename"] == "data.txt\n"
    assert cases["nfd_filename"]["kind"] == "unicode-normalization"
    assert cases["other_cwd"]["filename"] == "data.txt"
    assert cases["argv_string"]["filename"] == "ls -l"
    assert cases["missing_cwd"]["filename"] == "nodir"
    assert cases["missing_interpreter"]["filename"] == "./s1.sh"
    assert cases["missing_interpreter"]["lexists"] is True
    assert cases["crlf_shebang"]["filename"] == "./crlf.sh"
    assert cases["missing_loader"]["filename"] == "./patched"
    assert cases["missing_loader"]["lexists"] is True
    assert cases["empty_path"]["filename"] == ""
    assert cases["deleted_cwd"]["filename"] is None
    assert cases["enotdir_control"]["errno"] == 20
    assert cases["enotdir_control"]["exc"] == "NotADirectoryError"


def test_calls_and_strace_attempt():
    record = load("03_calls")
    assert record["meta"]["triggers"] == 11 and record["meta"]["runs_each"] == 5
    assert record["meta"]["total_runs"] == 55
    for row in record["calls"].values():
        assert row["identical_runs"] == 5
    calls = record["calls"]
    assert sum(1 for row in calls.values() if row["same_as_filename"]) == 9
    assert calls["execv_shebang"]["filename"] is None
    assert calls["execv_shebang"]["event_arg"] == "./s1.sh"
    assert calls["getcwd_deleted"]["filename"] is None
    assert calls["subprocess_cwd_missing"]["event_arg"] == "nodir"
    assert calls["subprocess_shebang"]["really_missing"] == "/no/such/python3"
    trace = record["syscall_trace"]
    assert trace["ran"] is True and trace["ptrace_blocked"] is True
    assert trace["seccomp_mode"] == "2"
    assert trace["stderr_head_display"] and all(
        line.startswith("strace:") for line in trace["stderr_head_display"])
    assert trace["stderr_head"] and all(
        line.startswith("strace:") for line in trace["stderr_head"])
    assert "/workspace" not in json.dumps(trace)


def test_exists_fixtures():
    record = load("04_exists")
    assert record["meta"]["cases"] == 6 and record["meta"]["total_runs"] == 30
    assert record["summary"]["euid"] != 0 and record["summary"]["root"] is False
    cases = record["cases"]
    assert record["summary"]["exists_false"] == 4
    assert cases["locked_parent"]["exists"] is False
    assert cases["locked_parent"]["open_errno"] == 13
    assert cases["unreadable_file"]["exists"] is True
    assert cases["unreadable_file"]["open_errno"] == 13
    assert cases["broken_symlink"]["lexists"] is True
    assert cases["normal_file"]["open_ok"] is True


def test_sources_all_verified():
    record = load("05_sources")
    assert record["missing"] == []
    assert record["docs_total"] == 11 and record["source_total"] == 15
    assert record["verified"] == record["total"] == 26


def test_quickfix_entries():
    record = load("06_quickfix")
    assert record["meta"]["total_lines"] == 3 and record["meta"]["diff_lines"] == [3]
    assert record["meta"]["modes"] == 8 and record["meta"]["runs_each"] == 5
    assert record["meta"]["uid"] != 0 and record["meta"]["euid"] != 0
    assert record["summary"]["before_ok"] == 2 and record["summary"]["after_ok"] == 8
    assert record["summary"]["total_runs"] == 80
    assert record["summary"]["identical_all"] == 16
    rows = record["rows"]
    before_line = rows["before"]["script_from_parent"]["stderr_last"]
    assert before_line == "FileNotFoundError: [Errno 2] No such file or directory: 'data.txt'"
    assert rows["before"]["script_from_parent"]["returncode"] == 1
    for mode in rows["after"]:
        assert rows["after"][mode]["returncode"] == 0
        assert rows["after"][mode]["stdout"] == "file next to the script\n"
        assert rows["after"][mode]["identical_runs"] == 5
    for mode in ("module_from_parent", "absolute_from_tmp", "symlink_in_links",
                 "symlink_from_base"):
        assert rows["before"][mode]["returncode"] == 1
    assert rows["before"]["absolute_from_tmp"]["cwd"] == "/tmp"
    assert "<temp>" in rows["before"]["absolute_from_tmp"]["argv"]


def test_quickfix_without_resolve_loses_the_symlink_modes():
    record = load("09_quickfix_noresolve")
    summary = record["summary"]
    assert record["meta"]["modes"] == 8 and record["meta"]["runs_each"] == 5
    assert summary["ok"] == 6 and summary["total_runs"] == 40
    assert summary["failed"] == ["symlink_in_links", "symlink_from_base"]
    for mode in summary["failed"]:
        assert record["rows"][mode]["stderr_last"].endswith("'<temp>/links/data.txt'")


def test_edge_cases_record():
    record = load("08_edges")
    assert record["summary"]["cases"] == 20 and record["summary"]["ok"] == 20
    cases = record["cases"]
    assert cases["bytes_missing"]["kind"] == "missing-file"
    assert cases["loop_errno40"]["kind"] == "not-enoent"
    assert cases["locked_parent_errno2"]["lexists"] is None
    assert cases["subprocess_bare_program"]["kind"] == "missing-program"


def test_missing_program_record():
    record = load("09_missing_tool")
    summary = record["summary"]
    assert summary["runs"] == 5 and summary["identical"] == 5
    assert summary["exc"] == "FileNotFoundError" and summary["errno"] == 2
    assert summary["filename"] == "definitely-missing-tool"
    assert summary["lexists"] is False and summary["which"] is None
    assert summary["kind"] == "missing-program"
    assert record["meta"]["which_tool"] is None and record["meta"]["which_ffmpeg"]


def test_nfc_lookup_record():
    record = load("10_nfc_lookup")
    summary = record["summary"]
    assert summary["runs"] == 5 and summary["identical"] == 5
    assert summary["disk_nfd"]["direct_errno"] == 2
    assert summary["disk_nfd"]["rebuilt_errno"] == 2
    assert summary["disk_nfd"]["matches"] == 1
    assert summary["disk_nfd"]["entry_is_nfd"] is True
    assert summary["disk_nfd"]["read_ok"] is True
    assert summary["disk_nfc"]["direct_errno"] == 2
    assert summary["disk_nfc"]["rebuilt"] == "opened"
    assert summary["disk_nfc"]["helper_ok"] is True


def test_env_crlf_record():
    record = load("12_env_crlf")
    summary = record["summary"]
    assert summary["runs"] == 5 and summary["identical"] == 5
    assert summary["crlf_raised"] is None and summary["crlf_returncode"] == 127
    assert summary["crlf_stderr_first"] == "env: 'python3\\r': No such file or directory"
    assert summary["crlf_shebang_token"] == "/usr/bin/env"
    assert summary["crlf_verdict"] == "crlf-shebang"
    assert summary["lf_returncode"] == 0 and summary["lf_stdout"] == "hi\n"
    assert record["meta"]["locale"].startswith("C")


def test_ls_newline_record():
    record = load("13_ls_newline")
    summary = record["summary"]
    assert summary["runs"] == 5 and summary["identical"] == 5
    assert "GNU coreutils" in summary["ls_version"]
    assert "'nl.txt'$'\\n'" in summary["tty_ls"]
    assert summary["ls_b"].rstrip().endswith("nl.txt\\n")
    assert summary["open_newline"].startswith("errno 2")


def test_module_verdicts():
    record = load("07_module")
    assert record["summary"]["correct"] == 15 and record["summary"]["cases"] == 15
    assert record["summary"]["kinds_used"] == 15
    assert record["constants"]["kinds"] == 17
    assert record["verdicts"]["enotdir_control"]["kind"] == "not-enoent"
    assert record["verdicts"]["missing_interpreter"]["kind"] == "missing-shebang-interpreter"
    assert record["summary"]["cli_rows"] == 10 and record["summary"]["cli_ok"] == 8
    assert record["cli"]["bad_call"]["returncode"] == 2
    assert record["cli"]["no_arguments"]["returncode"] == 2
