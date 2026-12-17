#!/usr/bin/env python3
"""GNU timeout's own exit statuses: 124, 137, 143, 0, with and without --preserve-status.

The second half asks who the signal lands on: without --foreground, timeout puts itself and the
command into one new process group and signals that group, so with -s KILL timeout dies of its own
SIGKILL. The same command therefore reads -9 to the parent that spawns timeout directly and 137
to a shell, and --foreground is what separates the two.
"""
from __future__ import annotations

import pathlib
import shlex
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402

RUNS = 5
PY = shlex.quote(sys.executable)
SLEEP = f"{PY} -c 'import time; time.sleep(5)'"
IGNORE = f"{PY} -c 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(5)'"
HANDLER0 = (f"{PY} -c 'import signal, sys, time; "
            "signal.signal(signal.SIGTERM, lambda *a: sys.exit(0)); time.sleep(5)'")

CASES = {
    "term_124": {
        "label": "timeout -s TERM 0.2 (no --preserve-status)",
        "command": f"timeout -s TERM 0.2 {SLEEP}",
    },
    "term_preserve_143": {
        "label": "timeout --preserve-status -s TERM 0.2",
        "command": f"timeout --preserve-status -s TERM 0.2 {SLEEP}",
    },
    "kill_137": {
        "label": "timeout -s KILL 0.2",
        "command": f"timeout -s KILL 0.2 {SLEEP}",
    },
    "kill_after_137": {
        "label": "timeout -s TERM --kill-after=0.2 0.2, child ignores TERM",
        "command": f"timeout -s TERM --kill-after=0.2 0.2 {IGNORE}",
    },
    "handler0_124": {
        "label": "timeout -s TERM 0.2, child handles TERM and exits 0",
        "command": f"timeout -s TERM 0.2 {HANDLER0}",
    },
    "handler0_preserve_0": {
        "label": "timeout --preserve-status -s TERM 0.2, child exits 0",
        "command": f"timeout --preserve-status -s TERM 0.2 {HANDLER0}",
    },
}


DEADLINE = 0.2
SLEEP_CODE = "import time; time.sleep(5)"

DIRECT = {
    "kill_direct": {
        "label": "timeout -s KILL 0.2, spawned by the parent without a shell",
        "argv": ["timeout", "-s", "KILL", str(DEADLINE)],
    },
    "kill_foreground": {
        "label": "timeout --foreground -s KILL 0.2, spawned without a shell",
        "argv": ["timeout", "--foreground", "-s", "KILL", str(DEADLINE)],
    },
    "term_direct": {
        "label": "timeout -s TERM 0.2, spawned without a shell",
        "argv": ["timeout", "-s", "TERM", str(DEADLINE)],
    },
}


def pgroup(pid: int) -> dict:
    """The pid and process group of one process, as /proc/<pid>/stat reports them."""
    try:
        fields = pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    except (FileNotFoundError, ProcessLookupError, IndexError):
        return {"pid": pid, "pgrp": None}
    return {"pid": pid, "pgrp": int(fields[2])}


def group_of(foreground: bool) -> dict:
    """Start timeout, then read whether it and its command share one process group of their own."""
    argv = ["timeout"] + (["--foreground"] if foreground else []) + ["5", "sleep", "5"]
    proc = subprocess.Popen(argv)
    time.sleep(0.4)
    child = None
    for entry in pathlib.Path("/proc").iterdir():
        if entry.name.isdigit() and pgroup(int(entry.name)).get("pid") == int(entry.name):
            try:
                fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            except OSError:
                continue
            if int(fields[1]) == proc.pid:
                child = int(entry.name)
                break
    mine, kids = pgroup(proc.pid), pgroup(child) if child else {"pgrp": None}
    proc.kill()
    proc.wait()
    return {"argv": argv, "timeout_pid": mine["pid"], "timeout_pgrp": mine["pgrp"],
            "child_pid": kids.get("pid"), "child_pgrp": kids["pgrp"],
            "own_group": mine["pgrp"] == mine["pid"],
            "child_in_that_group": kids.get("pgrp") == mine["pid"]}


def direct_runs() -> dict:
    record = {}
    for name, case in DIRECT.items():
        runs = []
        for _ in range(RUNS):
            started = time.perf_counter()
            done = subprocess.run(case["argv"] + [sys.executable, "-c", SLEEP_CODE],
                                  capture_output=True, text=True, timeout=20)
            runs.append({"returncode": done.returncode,
                         "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                         "stderr": done.stderr.strip()[:120]})
        record[name] = {
            "label": case["label"], "argv": case["argv"], "runs": runs,
            "returncodes": sorted({run["returncode"] for run in runs}),
            "elapsed_ms": sigprobe.summary([run["elapsed_ms"] for run in runs]),
            "stderr_first": runs[0]["stderr"],
        }
        print(f"{name:22} rc={record[name]['returncodes']} ms={record[name]['elapsed_ms']}")
    return record


def main() -> None:
    record = {"runs_each": RUNS, "cases": {}}
    for name, case in CASES.items():
        runs = []
        for _ in range(RUNS):
            started = time.perf_counter()
            done = subprocess.run(["/bin/sh", "-c", case["command"]], capture_output=True,
                                  text=True, timeout=20)
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            runs.append({"returncode": done.returncode, "elapsed_ms": elapsed,
                         "stderr": done.stderr.strip()[:120]})
        codes = sorted({run["returncode"] for run in runs})
        times = sigprobe.summary([run["elapsed_ms"] for run in runs])
        record["cases"][name] = {
            "label": case["label"], "command": case["command"], "runs": runs,
            "returncodes": codes, "elapsed_ms": times,
            "stderr_first": runs[0]["stderr"],
        }
        print(f"{name:22} rc={codes} ms={times}")
    record["direct"] = direct_runs()
    record["process_group"] = {"without_foreground": group_of(False),
                               "with_foreground": group_of(True)}
    print("process group:", record["process_group"])
    sigprobe.write("05_timeout.json", record)


if __name__ == "__main__":
    main()
