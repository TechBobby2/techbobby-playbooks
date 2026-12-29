#!/usr/bin/env python3
"""Experiment B: what argument did the failing call receive, and does it equal e.filename?

strace is present in this workspace (an extracted 6.13 binary) but ptrace is refused by the
container's seccomp filter, so no kernel syscall trace could be taken. The alternative is a
PEP 578 audit hook, which fires at the C call boundary with the argument passed to the call.
The attempt and its error are recorded with the result so the substitution is not hidden.
"""
from __future__ import annotations

import json
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_calls.json"
DRIVER = ROOT / "sandbox" / "call_driver.py"
sys.path.insert(0, str(ROOT / "sandbox"))

import call_driver  # noqa: E402

RUNS = 5
ORDER = call_driver.ORDER
STRACE = pathlib.Path(os.environ.get("STRACE_BIN", "/usr/bin/strace"))
STRACE_LIB = pathlib.Path(os.environ.get("STRACE_LIB", "/usr/lib/x86_64-linux-gnu"))


def strace_attempt() -> dict:
    record: dict = {"binary": str(STRACE), "exists": STRACE.exists(), "ran": False,
                    "ptrace_blocked": False, "stderr_head": [], "version": None}
    seccomp = "unknown"
    try:
        for line in open("/proc/self/status", encoding="utf-8"):
            if line.startswith("Seccomp:"):
                seccomp = line.split(":", 1)[1].strip()
    except OSError:
        pass
    record["seccomp_mode"] = seccomp
    if not STRACE.exists():
        return record
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = str(STRACE_LIB)
    version = subprocess.run([str(STRACE), "-V"], capture_output=True, text=True, env=env,
                             timeout=30)
    first = version.stdout.splitlines()[0] if version.stdout else ""
    record["version"] = first.split("-- version")[-1].strip() if "-- version" in first else first
    probe = subprocess.run([str(STRACE), "-f", "-e", "trace=openat", sys.executable, "-c",
                            "import os; os.open('/nonexistent-xyz', os.O_RDONLY)"],
                           capture_output=True, text=True, env=env, timeout=60)
    record["ran"] = True
    record["returncode"] = probe.returncode
    record["stderr_head"] = [line for line in probe.stderr.splitlines() if line.strip()][:4]
    record["stderr_head_display"] = [line.replace(str(STRACE), "strace")
                                    for line in record["stderr_head"]]
    record["display_note"] = "the binary's install path is shortened to 'strace'"
    record["ptrace_blocked"] = any("PTRACE_TRACEME" in line and "not permitted" in line
                                   for line in probe.stderr.splitlines())
    return record


def run_once(name: str) -> dict:
    folder = tempfile.mkdtemp(prefix=f"enoent-b-{name}-")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([sys.executable, str(DRIVER), name], cwd=folder,
                              capture_output=True, text=True, timeout=60, env=env)
        if done.returncode != 0:
            raise RuntimeError(f"{name}: driver exited {done.returncode}: {done.stderr[-300:]}")
        return json.loads(done.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    calls = {}
    for name in ORDER:
        runs = [run_once(name) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        calls[name] = first
    summary = {
        "triggers": len(ORDER),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for n in ORDER if calls[n]["identical_runs"] == RUNS),
        "same_as_filename": sum(1 for n in ORDER if calls[n]["same_as_filename"]),
        "filename_none": sum(1 for n in ORDER if calls[n].get("filename") is None),
        "named_file_exists": sum(1 for n in ORDER if calls[n].get("lexists") is True),
        "audited_events": sorted({calls[n]["event"] for n in ORDER if calls[n]["event"]}),
    }
    record = {"meta": {"triggers": len(ORDER), "runs_each": RUNS,
                       "total_runs": len(ORDER) * RUNS,
                       "python": platform.python_version(), "summary": summary},
              "order": ORDER, "calls": calls, "summary": summary,
              "syscall_trace": strace_attempt()}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print("strace:", json.dumps({k: record["syscall_trace"][k] for k in
                                 ("exists", "ran", "ptrace_blocked", "seccomp_mode",
                                  "stderr_head")}, ensure_ascii=False))
    for name in ORDER:
        row = calls[name]
        print(f"{name:24} event={row['event'] or '-':16} arg={str(row.get('event_arg'))!r:18} "
              f"filename={row['filename_repr']:20} same={row['same_as_filename']} "
              f"missing={row['really_missing']!r} identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
