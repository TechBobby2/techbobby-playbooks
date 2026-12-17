"""Shared helpers for the exit-status probes: run a code snippet four ways and summarise it."""
from __future__ import annotations

import base64
import json
import os
import pathlib
import shlex
import statistics
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
PY = sys.executable


def write(name: str, data: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / name).write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")


def summary(values: list[float]) -> dict:
    return {"median": round(statistics.median(values), 3), "min": round(min(values), 3),
            "max": round(max(values), 3), "n": len(values)}


def encoded(code: str) -> str:
    """A one-line Python program that runs ``code``, safe to put inside single shell quotes."""
    blob = base64.b64encode(code.encode()).decode()
    return f'import base64;exec(base64.b64decode("{blob}"))'


def shell_command(code: str) -> str:
    return f"{shlex.quote(PY)} -c {shlex.quote(encoded(code))}"


def popen(code: str, timeout: float = 10.0) -> dict:
    """Run through subprocess and report what Popen.returncode says."""
    done = subprocess.run([PY, "-c", code], capture_output=True, text=True, timeout=timeout)
    err = done.stderr.strip().splitlines()
    return {"returncode": done.returncode, "stderr_lines": len(err),
            "stderr_first": err[0][:160] if err else ""}


def status_of(argv: list[str]) -> dict:
    """Fork and exec any argv, then decode the wait status with the os.W* helpers."""
    devnull = os.open(os.devnull, os.O_WRONLY)
    pid = os.fork()
    if pid == 0:                         # pragma: no cover - the forked child execs away
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        os.close(devnull)
        os.execv(argv[0], argv)
        os._exit(127)
    os.close(devnull)
    _, status = os.waitpid(pid, 0)
    if os.WIFEXITED(status):
        return {"status": status, "kind": "exit", "exit_code": os.WEXITSTATUS(status),
                "signal": None, "core_dumped": False,
                "exitcode_api": os.waitstatus_to_exitcode(status)}
    if os.WIFSIGNALED(status):
        return {"status": status, "kind": "signal", "exit_code": None,
                "signal": os.WTERMSIG(status), "core_dumped": bool(os.WCOREDUMP(status)),
                "exitcode_api": os.waitstatus_to_exitcode(status)}
    return {"status": status, "kind": "other", "exit_code": None, "signal": None,
            "core_dumped": False, "exitcode_api": None}


def raw_status(code: str) -> dict:
    """The same decode for a snippet run by this interpreter."""
    return status_of([PY, "-c", code])


def shell_view(code: str, shell: str = "/bin/sh") -> dict:
    """Run the same snippet through a shell and read that shell's own $? and word.

    The shell's stderr is kept because a shell prints a word of its own for a child killed by a
    signal (``Killed``, ``Segmentation fault``); that word is what people paste into a search box.
    """
    command = f"{shell_command(code)}; printf '%s' \"$?\""
    done = subprocess.run([shell, "-c", command], capture_output=True, text=True, timeout=15)
    text = done.stdout.strip()
    return {"shell_code": int(text) if text.lstrip("-").isdigit() else None,
            "shell": os.path.realpath(shell), "stderr": done.stderr.strip()}


def os_system_view(code: str) -> dict:
    """os.system returns the raw wait status, not the exit code."""
    command = shell_command(code)
    status = os.system(command)
    return {"status": status, "decoded": os.waitstatus_to_exitcode(status)}


def bash_view(code: str) -> dict:
    """The same read through bash, when the host has one, to test the 128+n convention twice."""
    if not os.path.exists("/bin/bash"):
        return {"shell_code": None, "shell": None, "stderr": "", "available": False}
    view = shell_view(code, "/bin/bash")
    view["available"] = True
    return view


def proc_field(pid: int, field: str) -> int | None:
    try:
        with open(f"/proc/{pid}/status", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(field + ":"):
                    return int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError):
        return None
    return None
