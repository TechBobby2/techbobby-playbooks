"""A live re-run of a few recorded rules on the host that runs the tests.

The recorded numbers come from one host (CPython 3.12.16). Here the assertions are the
rules the playbook states: a missing file and a broken symlink both raise errno 2 with the
name on the exception, the quick fix resolves data.txt against __file__, the Unicode helper
opens an NFD entry stored on disk and raises with errno 2 and the full path when no entry
matches, a CRLF env shebang exits 127 without a Python exception, and the classifier and
CLI answer for the string cases.
"""
from __future__ import annotations

import errno
import json
import os
import pathlib
import subprocess
import sys
import unicodedata

import enoent
import unicode_lookup

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"


def _env() -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    return env


def test_live_missing_file_and_broken_symlink(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    try:
        open("missing.txt")
    except FileNotFoundError as exc:
        assert exc.errno == errno.ENOENT and exc.filename == "missing.txt"
        verdict = enoent.classify(exc)
    assert verdict["kind"] == "missing-file"
    os.symlink("target-nope", "link.txt")
    try:
        open("link.txt")
    except FileNotFoundError as exc:
        assert exc.errno == errno.ENOENT and exc.filename == "link.txt"
        assert os.path.lexists("link.txt") is True and os.path.exists("link.txt") is False
        verdict = enoent.classify(exc)
    assert verdict["kind"] == "broken-symlink"


def test_live_quickfix_resolves_data_txt_against_file(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "data.txt").write_text("file next to the script\n", encoding="utf-8")
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8")
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8")
    (project / "read.py").write_text(before, encoding="utf-8")
    failed = subprocess.run([sys.executable, "project/read.py"], cwd=tmp_path,
                            capture_output=True, text=True, timeout=60, env=_env())
    assert failed.returncode == 1
    assert failed.stderr.strip().endswith(
        "FileNotFoundError: [Errno 2] No such file or directory: 'data.txt'")
    (project / "read.py").write_text(after, encoding="utf-8")
    for cwd, argv in ((tmp_path, ["project/read.py"]),
                      (project, ["read.py"])):
        done = subprocess.run([sys.executable, *argv], cwd=cwd, capture_output=True,
                              text=True, timeout=60, env=_env())
        assert done.returncode == 0 and done.stdout == "file next to the script\n"


def test_live_unicode_helper_opens_nfd_entry_and_raises_with_errno(tmp_path):
    nfc_name = "\ud55c\uae00.txt"
    nfd_name = unicodedata.normalize("NFD", nfc_name)
    (tmp_path / nfd_name).write_text("payload\n", encoding="utf-8")
    try:
        open(tmp_path / nfc_name)
    except FileNotFoundError as exc:
        assert exc.errno == errno.ENOENT
    else:
        raise AssertionError("the NFC string opened an NFD entry")
    with unicode_lookup.open_by_nfc_name(str(tmp_path), nfc_name) as handle:
        assert handle.read() == "payload\n"
    wanted = "missing-\ud55c\uae00.txt"
    try:
        unicode_lookup.open_by_nfc_name(str(tmp_path), wanted)
    except FileNotFoundError as exc:
        assert exc.errno == errno.ENOENT
        assert exc.filename == os.path.join(str(tmp_path), wanted)
        assert exc.strerror == os.strerror(errno.ENOENT)
    else:
        raise AssertionError("the helper opened a name that is not on disk")


def test_live_env_shebang_with_crlf_exits_127(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    script = tmp_path / "envcrlf.py"
    script.write_bytes(b"#!/usr/bin/env python3\r\nprint('hi')\n")
    script.chmod(0o755)
    done = subprocess.run(["./envcrlf.py"], capture_output=True, text=True, timeout=30,
                          env={**os.environ, "LC_ALL": "C"})
    assert done.returncode == 127
    first = done.stderr.splitlines()[0]
    assert first.startswith("env: ") and "python3\\r" in first
    assert first.endswith(": No such file or directory")
    assert enoent._read_shebang(str(script)) == "/usr/bin/env"
    assert enoent.diagnose(2, "./envcrlf.py", call="subprocess")["kind"] == "crlf-shebang"


def test_live_diagnose_string_and_program_cases(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data.txt").write_text("x", encoding="utf-8")
    assert enoent.diagnose(2, "data.txt\n")["kind"] == "trailing-whitespace"
    assert enoent.diagnose(2, "out/a.txt")["kind"] == "missing-parent"
    assert enoent.diagnose(2, "~/data.txt")["kind"] == "tilde-not-expanded"
    assert enoent.diagnose(2, "nosuchprog", call="subprocess")["kind"] == "missing-program"
    assert enoent.diagnose(2, "ls -l", call="subprocess")["kind"] == "argv-string-command"
    assert enoent.diagnose(20, "data.txt/x")["kind"] == "not-enoent"


def test_live_cli_prints_verdict_and_json(tmp_path):
    cli = SANDBOX / "enoent.py"
    plain = subprocess.run([sys.executable, str(cli), "--errno", "2", "--filename", "out/a.txt"],
                           cwd=tmp_path, capture_output=True, text=True, timeout=60, env=_env())
    assert plain.returncode == 0
    assert plain.stdout.startswith("missing-parent\t")
    payload = subprocess.run([sys.executable, str(cli), "--errno", "2", "--filename",
                              "data.txt\n", "--json"], cwd=tmp_path, capture_output=True,
                             text=True, timeout=60, env=_env())
    report = json.loads(payload.stdout)
    assert report["kind"] == "trailing-whitespace" and report["lexists"] is False
