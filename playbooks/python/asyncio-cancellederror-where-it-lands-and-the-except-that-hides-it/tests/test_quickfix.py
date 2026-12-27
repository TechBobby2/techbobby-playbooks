"""The two quick-fix snippets and the five shell commands."""
from __future__ import annotations

import asyncio
import json
import pathlib
import subprocess
import sys
import textwrap

ROOT = pathlib.Path(__file__).resolve().parent.parent
SANDBOX = ROOT / "sandbox"
RESULTS = ROOT / "results"

BEFORE_LAST = "asyncio.exceptions.CancelledError"
AFTER = "cleanup ran\nshutdown complete"


def test_snippets_differ_from_line_17_only():
    before = (SANDBOX / "snippet_before.py").read_text(encoding="utf-8").splitlines()
    after = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    assert len(before) == 21 and len(after) == 23
    assert before[:16] == after[:16]
    assert before[18:] == after[20:]
    assert before[16] == "    await task"
    assert after[16] == "    for r in await asyncio.gather(task, return_exceptions=True):"
    assert after[17] == "        if isinstance(r, Exception):"
    assert after[18] == "            raise r"
    meta = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))["meta"]
    assert meta["diff_lines"] == [17]
    assert meta["after_diff_lines"] == [17, 18, 19]


def test_after_loop_reraises_real_errors_and_passes_a_cancel():
    """The three lines the fixed script adds: a cleanup ValueError comes out, a cancel does not."""
    lines = (SANDBOX / "snippet_after.py").read_text(encoding="utf-8").splitlines()
    loop = textwrap.dedent("\n".join(lines[16:19]))
    assert loop.startswith("for r in await asyncio.gather(task, return_exceptions=True):")

    async def cancelled_worker():
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            raise

    async def failing_worker():
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            raise ValueError("cleanup failed") from None

    source = ("async def guarded(task):\n" + textwrap.indent(loop, "    ")
              + "\n    return 'shutdown complete'\n")
    namespace: dict = {"asyncio": asyncio}
    exec(compile(source, "<quickfix loop>", "exec"), namespace)
    guarded = namespace["guarded"]

    async def shutting_down(worker):
        task = asyncio.create_task(worker())
        await asyncio.sleep(0.01)
        task.cancel()
        return await guarded(task)

    assert asyncio.run(shutting_down(cancelled_worker)) == "shutdown complete"
    try:
        asyncio.run(shutting_down(failing_worker))
    except ValueError as exc:
        assert str(exc) == "cleanup failed"
    else:
        raise AssertionError("the loop did not re-raise the cleanup ValueError")


def test_snippets_run_as_scripts():
    before = subprocess.run([sys.executable, "snippet_before.py"], capture_output=True,
                            text=True, timeout=30, cwd=SANDBOX)
    assert before.returncode == 1
    assert before.stdout.strip() == "cleanup ran"
    assert before.stderr.strip().splitlines()[-1] == BEFORE_LAST
    after = subprocess.run([sys.executable, "snippet_after.py"], capture_output=True,
                           text=True, timeout=30, cwd=SANDBOX)
    assert after.returncode == 0 and after.stderr == ""
    assert after.stdout.strip() == AFTER


def test_quickfix_record_and_commands():
    record = json.loads((RESULTS / "08_quickfix.json").read_text(encoding="utf-8"))
    assert record["meta"] == {"commands": 5, "runs_each": 5}
    assert len(record["commands"]) == 5
    assert all(row["identical_runs"] == 5 for row in record["commands"])
    assert record["commands"][0]["output_first_line"] == (
        "3.12.16 CancelledError BaseException object")
    assert record["commands"][1]["output_first_line"] == "cleanup ran"
    assert record["commands"][1]["status"] == 1
    assert record["commands"][1]["stderr_last"] == BEFORE_LAST
    assert record["commands"][2]["status"] == 0
    assert record["commands"][2]["stdout"] == AFTER
    assert record["commands"][3]["output_first_line"].startswith(
        "CANCELLED: gate swallowed-cancel - ")
    assert '"gate": "group-exception"' in record["commands"][4]["stdout"]
    snippets = json.loads((RESULTS / "10_snippets.json").read_text(encoding="utf-8"))
    assert snippets["meta"]["diff_lines"] == [17]
    assert snippets["meta"]["after_diff_lines"] == [17, 18, 19]
    assert snippets["meta"]["total_lines"] == 23
    assert snippets["files"]["before"]["identical_runs"] == 5
    assert snippets["files"]["after"]["identical_runs"] == 5
    assert snippets["files"]["before"]["returncode"] == 1
    assert snippets["files"]["after"]["returncode"] == 0
