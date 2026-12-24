"""Shared helpers for the recursion probes: run isolated interpreters and record the outcome."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def run_py(code: str, args: tuple = (), env: dict | None = None, timeout: float = 120,
           stack_kb: int | None = None) -> dict:
    """Run `code` in a fresh interpreter; record the exit code, signal and streams."""
    if stack_kb is None:
        command = [sys.executable, *args, "-c", code]
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=env)
    else:
        quoted = code.replace("'", "'\"'\"'")
        shell = (f"ulimit -s {stack_kb}; exec {sys.executable} "
                 + " ".join(args) + f" -c '{quoted}'")
        proc = subprocess.run(["bash", "-c", shell], capture_output=True, text=True,
                              timeout=timeout, env=env)
    rc = proc.returncode
    return {
        "returncode": rc,
        "exit": rc if rc >= 0 else None,
        "signal": -rc if rc < 0 else 0,
        "shell_code": 128 - rc if rc < 0 else rc,
        "stdout": proc.stdout.strip(),
        "stderr": proc.stderr.strip(),
    }


def last_json(text: str) -> dict | None:
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def repeat(fn, runs: int = 5) -> dict:
    """Call fn() `runs` times; keep the first record and how many runs matched it."""
    samples = [fn() for _ in range(runs)]
    base = json.dumps(samples[0], sort_keys=True, ensure_ascii=False)
    identical = sum(1 for sample in samples
                    if json.dumps(sample, sort_keys=True, ensure_ascii=False) == base)
    record = dict(samples[0])
    record["identical_runs"] = identical
    record["runs"] = runs
    return record


def save(name: str, payload: dict) -> pathlib.Path:
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / name
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


def timed(fn):
    start = time.perf_counter()
    value = fn()
    return value, (time.perf_counter() - start) * 1000.0
