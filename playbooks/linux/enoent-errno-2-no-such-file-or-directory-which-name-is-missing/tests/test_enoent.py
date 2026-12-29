"""enoent.diagnose() classifies every fixture, and the CLI answers for the same facts."""
from __future__ import annotations

import errno
import json
import os
import pathlib
import subprocess
import sys
import unicodedata

import pytest

import enoent
import enoent_cases
import unicode_lookup

ROOT = pathlib.Path(__file__).resolve().parents[1]
CLI = ROOT / "sandbox" / "enoent.py"

EXPECTED = {
    "missing_file": "missing-file",
    "missing_parent": "missing-parent",
    "broken_symlink": "broken-symlink",
    "tilde_path": "tilde-not-expanded",
    "trailing_newline": "trailing-whitespace",
    "nfd_filename": "unicode-normalization",
    "other_cwd": "relative-to-script",
    "argv_string": "argv-string-command",
    "missing_cwd": "missing-cwd",
    "missing_interpreter": "missing-shebang-interpreter",
    "crlf_shebang": "crlf-shebang",
    "missing_loader": "missing-elf-interpreter",
    "empty_path": "empty-path",
    "deleted_cwd": "deleted-cwd",
    "enotdir_control": "not-enoent",
}


@pytest.mark.parametrize("name", list(EXPECTED))
def test_case_gets_its_verdict(name, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = enoent_cases.run_case(name)
    assert result["raised"] is True, name
    assert result["kind"] == EXPECTED[name], (name, result["kind"], result.get("diag"))
    assert result["diag"]["suggestion"]


def test_case_errors_are_distinct_fixtures():
    assert len(enoent_cases.ORDER) == 15
    assert len(EXPECTED) == 15
    assert set(enoent_cases.ORDER) == set(EXPECTED)
    enoent_kinds = {kind for kind in EXPECTED.values() if kind != "not-enoent"}
    assert enoent_kinds == set(enoent.KINDS) - {"not-enoent", "unclassified", "missing-program"}
    assert len(enoent.KINDS) == 17


def test_enoent_cases_report_expected_errno(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = enoent_cases.run_case("missing_file")
    assert result["errno"] == 2 and result["exc"] == "FileNotFoundError"
    assert result["filename"] == "missing.txt" and result["lexists"] is False


def test_control_case_is_errno_20(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = enoent_cases.run_case("enotdir_control")
    assert result["errno"] == 20 and result["exc"] == "NotADirectoryError"


def test_named_file_exists_in_the_four_cases(tmp_path, monkeypatch):
    seen = []
    for name in ("broken_symlink", "missing_interpreter", "crlf_shebang", "missing_loader"):
        folder = tmp_path / name
        folder.mkdir()
        monkeypatch.chdir(folder)
        result = enoent_cases.run_case(name)
        assert result["lexists"] is True, name
        if name == "broken_symlink":
            assert result["exists"] is False, name
        else:
            assert result["exists"] is True, name
        seen.append(name)
    assert len(seen) == 4


def test_shebang_reader_keeps_the_carriage_return(tmp_path):
    crlf = tmp_path / "crlf.sh"
    crlf.write_bytes(b"#!/bin/sh\r\necho hi\n")
    assert enoent._read_shebang(str(crlf)) == "/bin/sh\r"
    lf = tmp_path / "lf.sh"
    lf.write_text("#!/usr/bin/env python3\nprint(1)\n", encoding="utf-8")
    assert enoent._read_shebang(str(lf)) == "/usr/bin/env"
    plain = tmp_path / "plain.sh"
    plain.write_text("echo hi\n", encoding="utf-8")
    assert enoent._read_shebang(str(plain)) is None


def test_elf_interpreter_reader():
    interp = enoent._elf_interpreter("/bin/true")
    assert interp is not None and interp.startswith("/lib")
    assert enoent._elf_interpreter(os.devnull) is None


def test_unicode_forms_differ(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = enoent_cases.run_case("nfd_filename")
    assert result["kind"] == "unicode-normalization"
    assert result["extra"]["nfc_exists"] is True
    assert unicodedata.normalize("NFC", result["filename"]) != result["filename"]


def test_diagnose_passes_through_other_errnos():
    verdict = enoent.diagnose(13, "locked/f.txt")
    assert verdict["kind"] == "not-enoent"
    assert "errno 13" in verdict["detail"]
    verdict = enoent.diagnose(2, None, call="getcwd")
    assert verdict["kind"] in ("deleted-cwd", "unclassified")


def test_empty_filename_classifies_empty():
    assert enoent.diagnose(2, "")["kind"] == "empty-path"


def test_relative_to_script_uses_the_script_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "project").mkdir()
    (tmp_path / "project" / "data.txt").write_text("x", encoding="utf-8")
    assert enoent.diagnose(2, "data.txt", script="project/read.py")["kind"] == \
        "relative-to-script"
    assert enoent.diagnose(2, "data.txt", script="elsewhere/read.py")["kind"] == \
        "missing-file"


def test_missing_parent_only_when_the_parent_is_absent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert enoent.diagnose(2, "out/a.txt")["kind"] == "missing-parent"
    (tmp_path / "out").mkdir()
    assert enoent.diagnose(2, "out/a.txt")["kind"] == "missing-file"


def test_classify_wraps_a_caught_oserror(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    try:
        os.symlink("nowhere", "link")
        open("link")
    except OSError as exc:
        verdict = enoent.classify(exc)
    assert verdict["kind"] == "broken-symlink"


def run_cli(args, cwd):
    return subprocess.run([sys.executable, str(CLI), *args], cwd=cwd,
                          capture_output=True, text=True, timeout=60)


def test_cli_prints_one_verdict_per_line(tmp_path):
    out = run_cli(["--errno", "2", "--filename", "out/a.txt"], tmp_path)
    assert out.returncode == 0
    first, _, rest = out.stdout.partition("\t")
    assert first == "missing-parent"
    assert "os.makedirs" in rest


def test_cli_json_matches_diagnose(tmp_path):
    (tmp_path / "data.txt").write_text("x", encoding="utf-8")
    out = run_cli(["--errno", "2", "--filename", "data.txt\n", "--json"], tmp_path)
    report = json.loads(out.stdout)
    assert report["kind"] == "trailing-whitespace"
    assert report["lexists"] is False


def test_cli_argv_string_and_exec(tmp_path):
    out = run_cli(["--errno", "2", "--filename", "ls -l", "--call", "subprocess"], tmp_path)
    assert out.stdout.startswith("argv-string-command\t")
    script = tmp_path / "s1.sh"
    script.write_text("#!/no/such/python3\necho hi\n", encoding="utf-8")
    script.chmod(0o755)
    out = run_cli(["--errno", "2", "--filename", "./s1.sh", "--call", "subprocess"], tmp_path)
    assert out.stdout.startswith("missing-shebang-interpreter\t")


def test_cli_rejects_unknown_call(tmp_path):
    out = run_cli(["--filename", "x", "--call", "stat"], tmp_path)
    assert out.returncode == 2
    assert "invalid choice" in out.stderr


def test_cli_not_enoent(tmp_path):
    out = run_cli(["--errno", "20", "--filename", "data.txt/x", "--json"], tmp_path)
    assert json.loads(out.stdout)["kind"] == "not-enoent"


def test_bytes_and_pathlike_filenames_are_decoded(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    verdict = enoent.diagnose(2, b"missing.txt")
    assert verdict["kind"] == "missing-file" and verdict["filename"] == "missing.txt"
    assert enoent.diagnose(2, bytearray(b"missing.txt"))["kind"] == "missing-file"
    assert enoent.diagnose(2, b"")["kind"] == "empty-path"
    assert enoent.diagnose(2, pathlib.Path("missing.txt"))["kind"] == "missing-file"


def test_embedded_nul_is_not_a_missing_file():
    verdict = enoent.diagnose(2, "da\x00ta.txt")
    assert verdict["kind"] == "unclassified"
    assert verdict["lexists"] is None
    assert "NUL" in verdict["detail"]


def test_symlink_loop_is_eloop_not_a_broken_link(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.symlink("loop", "loop")
    verdict = enoent.diagnose(errno.ELOOP, "loop")
    assert verdict["kind"] == "not-enoent" and "ELOOP" in verdict["detail"]
    verdict = enoent.diagnose(2, "loop")
    assert verdict["kind"] == "unclassified"
    assert "loops back" in verdict["detail"]


def test_locked_parent_cannot_be_judged(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "data.txt").write_text("x", encoding="utf-8")
    os.chmod(locked, 0)
    try:
        verdict = enoent.diagnose(2, "locked/data.txt")
        assert verdict["kind"] == "unclassified"
        assert verdict["lexists"] is None
        assert "PermissionError" in verdict["detail"]
        assert enoent._lexists("locked/data.txt") is None
        assert enoent.diagnose(errno.EACCES, "locked/data.txt")["kind"] == "not-enoent"
        assert "EACCES" in enoent.diagnose(errno.EACCES, "locked/data.txt")["detail"]
        try:
            open("locked/data.txt")
        except OSError as exc:
            assert enoent.classify(exc)["kind"] == "not-enoent"
    finally:
        os.chmod(locked, 0o755)


def test_tilde_with_literal_directory_and_expanded_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "~").mkdir()
    verdict = enoent.diagnose(2, "~/data.txt")
    assert verdict["kind"] == "tilde-not-expanded"
    assert "named '~' exists" in verdict["detail"]
    home = tmp_path / "home"
    home.mkdir()
    (home / "data.txt").write_text("x", encoding="utf-8")
    monkeypatch.setenv("HOME", str(home))
    verdict = enoent.diagnose(2, "~/data.txt")
    assert verdict["kind"] == "tilde-not-expanded"
    assert "expanded path" in verdict["detail"]


def test_trailing_whitespace_names_the_existing_stripped_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data.txt").write_text("x", encoding="utf-8")
    verdict = enoent.diagnose(2, "data.txt\n")
    assert verdict["kind"] == "trailing-whitespace"
    assert "'data.txt'" in verdict["detail"] and "exists" in verdict["detail"]
    inside = enoent.diagnose(2, "da\nta.txt")
    assert inside["detail"].startswith("The name carries a newline")


def test_missing_parent_names_the_first_missing_component(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    verdict = enoent.diagnose(2, "a/b/c.txt")
    assert verdict["kind"] == "missing-parent"
    assert "first component that is missing is 'a'" in verdict["detail"]
    assert enoent.diagnose(2, "nodir/")["kind"] == "missing-file"


def test_absolute_missing_file_names_its_parent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "here").mkdir()
    verdict = enoent.diagnose(2, str(tmp_path / "here" / "nope.txt"))
    assert verdict["kind"] == "missing-file"
    assert str(tmp_path / "here") in verdict["detail"]


def test_subprocess_bare_name_is_a_path_search(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    verdict = enoent.diagnose(2, "nosuchprog", call="subprocess")
    assert verdict["kind"] == "missing-program" and "PATH" in verdict["detail"]
    assert enoent.diagnose(2, "nosuchprog -x", call="subprocess")["kind"] == \
        "argv-string-command"
    assert enoent.diagnose(2, "./my script.sh", call="subprocess")["kind"] == "missing-file"
    assert enoent.diagnose(2, "nosuchprog")["kind"] == "missing-file"


def test_missing_program_from_subprocess_get_its_own_verdict(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(OSError) as caught:
        subprocess.run(["definitely-missing-tool"])
    exc = caught.value
    assert exc.errno == 2 and exc.filename == "definitely-missing-tool"
    assert os.path.lexists(exc.filename) is False
    assert enoent.classify(exc, call="subprocess")["kind"] == "missing-program"
    verdict = enoent.diagnose(2, "definitely-missing-tool", call="subprocess")
    assert "shutil.which()" in verdict["suggestion"] and "None" in verdict["detail"]


def test_env_shebang_with_crlf_is_a_crlf_shebang(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "envcrlf.py"
    script.write_bytes(b"#!/usr/bin/env python3\r\nprint('hi')\n")
    script.chmod(0o755)
    done = subprocess.run(["./envcrlf.py"], capture_output=True, text=True, timeout=30,
                          env={**os.environ, "LC_ALL": "C"})
    assert done.returncode == 127
    # GNU env's quoting of the control character differs between coreutils releases
    # (env: 'python3\r' here, env: $'python3\r' on newer GNU env); the argument is the same.
    first = done.stderr.splitlines()[0]
    assert first.startswith("env: ") and "python3\\r" in first
    assert first.endswith(": No such file or directory")
    assert enoent._read_shebang(str(script)) == "/usr/bin/env"
    verdict = enoent.diagnose(2, "./envcrlf.py", call="subprocess")
    assert verdict["kind"] == "crlf-shebang"
    assert "python3\\r" in verdict["detail"] and "127" in verdict["detail"]
    lf = tmp_path / "envlf.py"
    lf.write_bytes(b"#!/usr/bin/env python3\nprint('hi')\n")
    lf.chmod(0o755)
    ok = subprocess.run(["./envlf.py"], capture_output=True, text=True, timeout=30,
                        cwd=tmp_path)
    assert ok.returncode == 0 and ok.stdout == "hi\n"


def test_nfd_on_disk_is_answered_with_the_listdir_entry(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    nfc_name = "\ud55c\uae00.txt"
    nfd_name = unicodedata.normalize("NFD", nfc_name)
    (tmp_path / nfd_name).write_text("payload\n", encoding="utf-8")
    verdict = enoent.diagnose(2, nfc_name)
    assert verdict["kind"] == "unicode-normalization"
    assert "os.listdir()" in verdict["suggestion"]
    assert "as stored on disk" in verdict["suggestion"]
    assert enoent._nfc_match_on_disk(nfc_name) == nfd_name
    with open(tmp_path / enoent._nfc_match_on_disk(nfc_name), encoding="utf-8") as handle:
        assert handle.read() == "payload\n"
    rebuilt = unicodedata.normalize("NFC", nfc_name)
    assert rebuilt == nfc_name and not (tmp_path / rebuilt).exists()


def test_nfc_helper_raises_errno_and_filename_when_no_entry_matches(tmp_path):
    (tmp_path / "data.txt").write_text("x", encoding="utf-8")
    wanted = "missing-\ud55c\uae00.txt"
    with pytest.raises(FileNotFoundError) as caught:
        unicode_lookup.open_by_nfc_name(str(tmp_path), wanted)
    exc = caught.value
    assert exc.errno == errno.ENOENT
    assert exc.filename == os.path.join(str(tmp_path), wanted)
    assert exc.strerror == os.strerror(errno.ENOENT)
    assert str(exc).startswith(f"[Errno {errno.ENOENT}]")


def test_nfc_helper_opens_the_nfd_entry_stored_on_disk(tmp_path):
    nfc_name = "\ud55c\uae00.txt"
    nfd_name = unicodedata.normalize("NFD", nfc_name)
    (tmp_path / nfd_name).write_text("payload\n", encoding="utf-8")
    with unicode_lookup.open_by_nfc_name(str(tmp_path), nfc_name) as handle:
        assert handle.read() == "payload\n"


def test_getcwd_other_error_is_not_a_deleted_directory(monkeypatch):
    def fail():
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr(enoent.os, "getcwd", fail)
    verdict = enoent.diagnose(2, None, call="getcwd")
    assert verdict["kind"] == "unclassified"
    assert "errno 13" in verdict["detail"]


def test_shebang_reader_stops_at_a_nul(tmp_path):
    script = tmp_path / "n.sh"
    script.write_bytes(b"#!/bin/sh\x00 -x\n")
    assert enoent._read_shebang(str(script)) == "/bin/sh"
    assert enoent._read_shebang(str(tmp_path / "missing.sh")) is None


def test_diagnose_does_not_raise_for_loop_or_null_inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    os.symlink("loop", "loop")
    for errno_value, name in ((2, "loop"), (40, "loop"), (2, "a\x00b"), (2, b"x")):
        verdict = enoent.diagnose(errno_value, name)
        assert verdict["kind"] in enoent.KINDS
