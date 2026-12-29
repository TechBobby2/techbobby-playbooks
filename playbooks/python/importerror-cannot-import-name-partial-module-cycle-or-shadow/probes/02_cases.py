#!/usr/bin/env python3
"""Run every module-layout case in a fresh temporary folder, five times, and record the result."""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "02_cases.json"
sys.path.insert(0, str(ROOT / "sandbox"))

from cases import CASES  # noqa: E402 - the fixture definitions
import importcycle  # noqa: E402 - the module that parses the error line

RUNS = 5


def prepare(folder: pathlib.Path, files: dict[str, str]) -> None:
    for rel, content in files.items():
        path = folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def run_case(name: str, spec: dict, folder: pathlib.Path) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    runs = []
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, *spec["argv"]], cwd=folder,
                              capture_output=True, text=True, timeout=60, env=env)
        for cache in folder.rglob("__pycache__"):
            shutil.rmtree(cache, ignore_errors=True)
        # Keep exactly what the interpreter printed, including the absolute path of the
        # file in the parenthesised part of an ImportError line.
        stderr = done.stderr
        stdout = done.stdout
        lines = [line for line in stderr.splitlines() if line.strip()]
        runs.append({"returncode": done.returncode, "stdout": stdout.strip(),
                     "stderr_last": lines[-1] if lines else "",
                     "stderr_lines": len(lines)})
    keys = [json.dumps({k: row[k] for k in ("returncode", "stdout", "stderr_last")},
                       sort_keys=True) for row in runs]
    first = runs[0]
    parsed = None
    if first["returncode"] != 0 and first["stderr_last"]:
        try:
            parsed = importcycle.parse_error(first["stderr_last"])
        except ValueError:
            parsed = None
    return {
        "name": name,
        "argv": spec["argv"],
        "files": sorted(spec["files"]),
        "returncode": first["returncode"],
        "stdout": first["stdout"],
        "stderr_last": first["stderr_last"],
        "stderr_lines": first["stderr_lines"],
        "failed": first["returncode"] != 0,
        "error_class": (parsed["exc"] if parsed else
                        (first["stderr_last"].split(":", 1)[0] if first["stderr_last"] else "")),
        "kind": parsed["kind"] if parsed else "none",
        "attr_name": parsed["name"] if parsed else None,
        "module": parsed["module"] if parsed else None,
        "partial": bool(parsed["partial"]) if parsed else False,
        "hint": "most likely due to a circular import" in first["stderr_last"],
        "path": parsed["path"] if parsed else None,
        "identical_runs": keys.count(keys[0]),
    }


def main() -> None:
    rows = {}
    for name, spec in CASES.items():
        with tempfile.TemporaryDirectory(prefix="ic99-") as tmp:
            folder = pathlib.Path(tmp)
            prepare(folder, spec["files"])
            row = run_case(name, spec, folder)
        rows[name] = row
        print(f"{name:22} rc={row['returncode']} kind={row['kind']:18} "
              f"identical={row['identical_runs']}/5 "
              f"err={row['stderr_last'][:80]!r}")
    record = {
        "meta": {"cases": len(rows), "runs_each": RUNS, "python": sys.version.split()[0],
                 "total_runs": len(rows) * RUNS},
        "cases": rows,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    failed = [name for name, row in rows.items() if row["failed"]]
    circular = [name for name, row in rows.items() if row["kind"] == "circular-import"]
    print(f"cases={len(rows)} failed={len(failed)} circular={len(circular)} "
          f"all_identical={all(row['identical_runs'] == RUNS for row in rows.values())}")


if __name__ == "__main__":
    main()
