"""Two live runs in fresh interpreters: the keeper retrieves failures; a bare create_task does not."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

CHILD = pathlib.Path(__file__).resolve().with_name("live_keeper_child.py")


def run(mode: str) -> dict:
    done = subprocess.run([sys.executable, str(CHILD), mode], capture_output=True, text=True,
                          timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_live_keeper_retrieves_both_failures_and_the_loop_logs_nothing():
    result = run("keeper")
    assert result["counts"] == {"ok": 1, "cancelled": 0, "failed": 2}
    assert result["errors"] == [["a", "ValueError", "a"], ["b", "ValueError", "b"]]
    assert result["drain"] == {"count": 3, "ok": 1, "cancelled": 0, "failed": 2, "pending": 0}
    assert result["contexts"] == []


def test_live_bare_discarded_task_reaches_the_loop_handler():
    result = run("bare")
    assert result["contexts"] == ["Task exception was never retrieved"]
