#!/usr/bin/env python3
"""A program that is not installed: subprocess.run(["definitely-missing-tool"]), five runs.

Each run starts a fresh child interpreter in a fresh temporary folder. The child calls
subprocess.run with a list holding one bare program name that is not on PATH, catches the
OSError, and reports the exception class, errno, filename, os.path.lexists(filename),
os.path.exists(filename), shutil.which(name) and the enoent.diagnose() verdict.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile

HERE = __import__("pathlib").Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "09_missing_tool.json"
TOOL = "definitely-missing-tool"
RUNS = 5

CHILD = r"""
import json, os, shutil, subprocess, sys
name = sys.argv[1]
sys.path.insert(0, sys.argv[2])
import enoent
result = {"name": name, "which": shutil.which(name)}
try:
    subprocess.run([name])
except OSError as exc:
    filename = exc.filename
    result.update({
        "raised": True, "exc": type(exc).__name__, "errno": exc.errno,
        "filename": filename, "strerror": exc.strerror, "message": str(exc),
        "lexists": None if filename is None else os.path.lexists(filename),
        "exists": None if filename is None else os.path.exists(filename),
    })
    verdict = enoent.diagnose(exc.errno, filename, call="subprocess")
    result["kind"] = verdict["kind"]
    result["detail"] = verdict["detail"]
    result["suggestion"] = verdict["suggestion"]
else:
    result.update({"raised": False})
print(json.dumps(result, ensure_ascii=False))
"""


def run_once() -> dict:
    folder = tempfile.mkdtemp(prefix="enoent-tool-")
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        done = subprocess.run([sys.executable, "-c", CHILD, TOOL, str(ROOT / "sandbox")],
                              cwd=folder, capture_output=True, text=True, timeout=60, env=env)
        if done.returncode != 0:
            raise RuntimeError(f"child exited {done.returncode}: {done.stderr[-300:]}")
        return json.loads(done.stdout)
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    runs = [run_once() for _ in range(RUNS)]
    keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
    first = dict(runs[0])
    first["identical_runs"] = keys.count(keys[0])
    summary = {
        "runs": RUNS,
        "identical": sum(1 for key in keys if key == keys[0]),
        "raised": first.get("raised"),
        "exc": first.get("exc"),
        "errno": first.get("errno"),
        "filename": first.get("filename"),
        "lexists": first.get("lexists"),
        "exists": first.get("exists"),
        "which": first.get("which"),
        "kind": first.get("kind"),
    }
    record = {
        "meta": {"tool": TOOL, "runs_each": RUNS, "python": platform.python_version(),
                 "uid": os.getuid(), "euid": os.geteuid(),
                 "which_ffmpeg": shutil.which("ffmpeg"),
                 "which_tool": shutil.which(TOOL)},
        "first": first,
        "runs": runs,
        "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["meta"], indent=1))
    print(json.dumps(summary, indent=1))
    print(json.dumps(first, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
