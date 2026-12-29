#!/usr/bin/env python3
"""Experiment A: fifteen cases, five fresh runs each, recording errno, filename and lexists."""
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
OUT = ROOT / "results" / "02_cases.json"
DRIVER = ROOT / "sandbox" / "enoent_cases.py"
sys.path.insert(0, str(ROOT / "sandbox"))

import enoent_cases  # noqa: E402

RUNS = 5
ORDER = enoent_cases.ORDER


def run_once(name: str) -> dict:
    folder = tempfile.mkdtemp(prefix=f"enoent-a-{name}-")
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


def text_of(value) -> str:
    if value is None:
        return "None"
    return repr(value)


def main() -> None:
    cases = {}
    for name in ORDER:
        runs = [run_once(name) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = runs[0]
        first = dict(first)
        first["filename_repr"] = text_of(first.get("filename"))
        first["identical_runs"] = keys.count(keys[0])
        cases[name] = first
    enoent = [n for n in ORDER if cases[n].get("errno") == 2]
    summary = {
        "cases": len(ORDER),
        "runs_each": RUNS,
        "total_runs": len(ORDER) * RUNS,
        "identical_all": sum(1 for n in ORDER if cases[n]["identical_runs"] == RUNS),
        "enoent": len(enoent),
        "enotdir": sum(1 for n in ORDER if cases[n].get("errno") == 20),
        "named_lexists": sum(1 for n in ORDER if cases[n].get("lexists") is True),
        "named_exists": sum(1 for n in ORDER if cases[n].get("exists") is True),
        "filename_none": sum(1 for n in ORDER if cases[n].get("filename") is None),
        "filename_empty": sum(1 for n in ORDER if cases[n].get("filename") == ""),
        "kinds": len({cases[n].get("kind") for n in ORDER}),
    }
    record = {"meta": {"cases": len(ORDER), "runs_each": RUNS, "total_runs": len(ORDER) * RUNS,
                       "python": platform.python_version(), "summary": summary},
              "order": ORDER, "cases": cases, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for name in ORDER:
        row = cases[name]
        print(f"{name:20} errno={row.get('errno')} filename={row['filename_repr']:24} "
              f"lexists={row.get('lexists')} kind={row.get('kind')} "
              f"identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
