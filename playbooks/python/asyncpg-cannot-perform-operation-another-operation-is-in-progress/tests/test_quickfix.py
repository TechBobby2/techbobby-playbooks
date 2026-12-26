"""The two quick-fix snippets and the five shell commands."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

import pgprobe

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
RESULTS = ROOT / "results"


def test_snippets_differ_on_one_line():
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8").splitlines()
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    assert len(before) == len(after) == 22
    diff = [index for index, (left, right) in enumerate(zip(before, after), start=1)
            if left != right]
    assert diff == [8]
    assert "asyncpg.connect(os.environ" in before[7]
    assert "asyncpg.create_pool(os.environ" in after[7]
    assert 'SELECT \'first\' FROM (SELECT pg_sleep(0.2)) AS s' in "\n".join(before)


def test_snippets_run_as_scripts():
    import pytest

    try:
        pgprobe.bin_dir()
    except SystemExit as exc:
        pytest.skip(f"no PostgreSQL server binaries on this machine: {exc}")
    with pgprobe.Cluster("snippet-test") as cluster:
        env = dict(os.environ, DATABASE_URL=cluster.uri())
        before = subprocess.run([sys.executable, "snippet_before.py"], capture_output=True,
                                text=True, timeout=60, cwd=SANDBOX, env=env)
        assert before.returncode == 0 and before.stderr == ""
        assert before.stdout.strip() == (
            "str: first\n"
            "InterfaceError: cannot perform operation: another operation is in progress")
        after = subprocess.run([sys.executable, "snippet_after.py"], capture_output=True,
                               text=True, timeout=60, cwd=SANDBOX, env=env)
        assert after.returncode == 0 and after.stderr == ""
        assert after.stdout.strip() == "str: first\nstr: second"


def test_quickfix_record_and_commands():
    record = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
    assert record["meta"] == {"commands": 5, "runs_each": 5}
    assert len(record["commands"]) == 5
    assert all(row["identical_runs"] == 5 and row["status"] == 0 for row in record["commands"])
    assert record["commands"][0]["output_first_line"] == "0.32.0"
    assert record["commands"][1]["output_first_line"].startswith("InterfaceError: cannot perform")
    assert record["commands"][2]["output_first_line"] == "str: second"
    assert record["commands"][3]["output_first_line"].startswith("another-operation:")
    assert '"kind": "closed"' in record["commands"][4]["stdout"]
    snippets = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
    assert snippets["meta"]["diff_lines"] == [8]
    assert snippets["files"]["before"]["identical_runs"] == 5
    assert snippets["files"]["after"]["identical_runs"] == 5
