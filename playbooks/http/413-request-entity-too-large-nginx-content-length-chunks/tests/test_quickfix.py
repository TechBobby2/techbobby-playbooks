"""The two quick-fix snippets and the five shell commands."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
RESULTS = ROOT / "results"


def test_snippets_differ_on_one_line():
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8").splitlines()
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    assert len(before) == len(after) == 20
    diff = [index for index, (left, right) in enumerate(zip(before, after), start=1)
            if left != right]
    assert diff == [8]
    assert "client_max_size=1024" in before[7]
    assert "client_max_size=2048" in after[7]
    assert any('data=b"x" * 1500' in line for line in before)


def test_snippets_run_as_scripts():
    before = subprocess.run([sys.executable, "snippet_before.py"], capture_output=True,
                            text=True, timeout=60, cwd=SANDBOX)
    assert before.returncode == 0 and before.stderr == ""
    assert before.stdout.strip() == (
        "413 Request Entity Too Large Maximum request body size 1024 exceeded.")
    after = subprocess.run([sys.executable, "snippet_after.py"], capture_output=True,
                           text=True, timeout=60, cwd=SANDBOX)
    assert after.returncode == 0 and after.stderr == ""
    assert after.stdout.strip() == '200 OK {"bytes": 1500}'


def test_quickfix_record_and_commands():
    record = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
    assert record["meta"] == {"commands": 5, "runs_each": 5}
    assert len(record["commands"]) == 5
    assert all(row["identical_runs"] == 5 and row["status"] == 0 for row in record["commands"])
    assert record["commands"][0]["output_first_line"] == "1048576"
    assert record["commands"][1]["output_first_line"] == "1048576 1048576"
    assert record["commands"][2]["output_first_line"].startswith("413 Request Entity Too Large")
    assert record["commands"][3]["output_first_line"].startswith(
        "layers: cloudflare=100 MiB, nginx=25 MiB, aiohttp=1 MiB -> lowest limit: aiohttp at 1 MiB")
    assert '"kind": "aiohttp-body"' in record["commands"][4]["stdout"]
    snippets = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
    assert snippets["meta"]["diff_lines"] == [8]
    assert snippets["files"]["before"]["identical_runs"] == 5
    assert snippets["files"]["after"]["identical_runs"] == 5
