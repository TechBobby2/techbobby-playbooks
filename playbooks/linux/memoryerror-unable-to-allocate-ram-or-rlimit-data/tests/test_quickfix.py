"""The two quick-fix snippets and the five shell commands."""
from __future__ import annotations

import json
import pathlib
import resource
import subprocess
import sys
import textwrap

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
RESULTS = ROOT / "results"
DATA_LIMIT = 2 * 1024 * 1024 * 1024

BEFORE_LAST = ("numpy._core._exceptions._ArrayMemoryError: Unable to allocate 2.00 GiB for "
               "an array with shape (16384, 16384) and data type float64")
AFTER = "1073741824 float32 1.0"


def test_snippets_differ_from_line_5_only():
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8").splitlines()
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    assert len(before) == 8 and len(after) == 8
    assert before[:4] == after[:4]
    assert before[5:] == after[5:]
    assert before[4] == "DTYPE = np.float64"
    assert after[4] == "DTYPE = np.float32"
    meta = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))["meta"]
    assert meta["diff_lines"] == [5]
    assert meta["after_diff_lines"] == [5]


def _limit_data():
    """Give the child the article's 2 GiB RLIMIT_DATA, whatever the runner's default."""
    resource.setrlimit(resource.RLIMIT_DATA, (DATA_LIMIT, DATA_LIMIT))


def test_snippets_run_as_scripts():
    before = subprocess.run([sys.executable, "snippet_before.py"], capture_output=True,
                            text=True, timeout=60, cwd=SANDBOX, preexec_fn=_limit_data)
    assert before.returncode == 1
    assert before.stdout.strip() == ""
    assert before.stderr.strip().splitlines()[-1] == BEFORE_LAST
    after = subprocess.run([sys.executable, "snippet_after.py"], capture_output=True,
                           text=True, timeout=60, cwd=SANDBOX, preexec_fn=_limit_data)
    assert after.returncode == 0 and after.stderr == ""
    assert after.stdout.strip() == AFTER


def test_block_total_runs():
    done = subprocess.run([sys.executable, "block_total.py"], capture_output=True, text=True,
                          timeout=60, cwd=SANDBOX)
    assert done.returncode == 0
    assert done.stdout.strip() == "16777216.0"


def test_quickfix_record_and_commands():
    record = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
    assert record["meta"] == {"commands": 5, "runs_each": 5}
    assert len(record["commands"]) == 5
    assert all(row["identical_runs"] == 5 for row in record["commands"])
    assert record["commands"][0]["output_first_line"] == "3.12.16 2.5.4"
    assert record["commands"][1]["status"] == 1
    assert record["commands"][1]["stderr_last"] == BEFORE_LAST
    assert record["commands"][2]["status"] == 0
    assert record["commands"][2]["stdout"] == AFTER
    assert record["commands"][3]["output_first_line"].startswith(
        "numpy-array: gate halve-dtype - ")
    assert '"gate": "not-a-memory-error"' in record["commands"][4]["stdout"]
    snippets = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
    assert snippets["meta"]["diff_lines"] == [5]
    assert snippets["meta"]["after_diff_lines"] == [5]
    assert snippets["meta"]["total_lines"] == 8
    assert snippets["files"]["before"]["identical_runs"] == 5
    assert snippets["files"]["after"]["identical_runs"] == 5
    assert snippets["files"]["before"]["returncode"] == 1
    assert snippets["files"]["after"]["returncode"] == 0


def test_block_total_source_is_small():
    source = textwrap.dedent((SANDBOX / "block_total.py").read_text(encoding="utf-8"))
    assert "block_rows: int = 1024" in source
    assert "print(block_total(4096, 4096))" in source
