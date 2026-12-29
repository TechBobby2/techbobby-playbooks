#!/usr/bin/env python3
"""The Quick fix: Before/After snippets that differ on one line, run eight ways, five times.

Also runs the After line with ``Path(__file__).parent`` (no ``.resolve()``) through the same
eight modes and records which modes it loses (results/09_quickfix_noresolve.json).
"""
from __future__ import annotations

import hashlib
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
OUT = ROOT / "results" / "06_quickfix.json"
OUT_NORESOLVE = ROOT / "results" / "09_quickfix_noresolve.json"
BEFORE = ROOT / "sandbox" / "snippet_before.py"
AFTER = ROOT / "sandbox" / "snippet_after.py"
AFTER_NORESOLVE = ROOT / "sandbox" / "snippet_after_noresolve.py"
RUNS = 5
CONTENT = "file next to the script\n"
MODES = {
    "script_in_project": {"cwd": "project", "argv": ["read.py"], "links": False},
    "script_from_parent": {"cwd": "base", "argv": ["project/read.py"], "links": False},
    "import_from_project": {"cwd": "project", "argv": ["-c", "import read"], "links": False},
    "import_from_parent": {"cwd": "base", "argv": ["-c", "import project.read"],
                           "links": False},
    "module_from_parent": {"cwd": "base", "argv": ["-m", "project.read"], "links": False},
    "absolute_from_tmp": {"cwd": "tmp", "argv": ["{base}/project/read.py"], "links": False},
    "symlink_in_links": {"cwd": "links", "argv": ["read.py"], "links": True},
    "symlink_from_base": {"cwd": "base", "argv": ["links/read.py"], "links": True},
}
CWD_LABELS = {
    "project": "project/",
    "base": "the folder holding project/",
    "links": "links/",
    "tmp": "/tmp",
}


def run_mode(code: str, mode: str) -> dict:
    spec = MODES[mode]
    base = tempfile.mkdtemp(prefix=f"enoent-q-{mode}-")
    project = pathlib.Path(base) / "project"
    project.mkdir()
    (project / "data.txt").write_text(CONTENT, encoding="utf-8")
    (project / "read.py").write_text(code, encoding="utf-8")
    if spec["links"]:
        links = pathlib.Path(base) / "links"
        links.mkdir()
        os.symlink("../project/read.py", links / "read.py")
    cwd = {"project": project, "base": pathlib.Path(base), "links": pathlib.Path(base) / "links",
           "tmp": pathlib.Path("/tmp")}[spec["cwd"]]
    argv = [part.replace("{base}", base) for part in spec["argv"]]
    display = [part.replace("{base}", "<temp>") for part in spec["argv"]]
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    try:
        runs = []
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, *argv], cwd=cwd, capture_output=True,
                                  text=True, timeout=60, env=env)
            lines = [line for line in done.stderr.splitlines() if line.strip()]
            stdout = done.stdout.replace(base, "<temp>")
            stderr_last = (lines[-1] if lines else "").replace(base, "<temp>")
            runs.append({"returncode": done.returncode, "stdout": stdout,
                         "stderr_last": stderr_last})
        keys = [json.dumps(row, sort_keys=True) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        first["argv"] = "python3 " + " ".join(display)
        first["cwd"] = CWD_LABELS[spec["cwd"]]
        return first
    finally:
        shutil.rmtree(base, ignore_errors=True)


def layout(code: str) -> tuple[dict, dict]:
    rows = {mode: run_mode(code, mode) for mode in MODES}
    summary = {
        "modes": len(MODES),
        "runs_each": RUNS,
        "total_runs": len(MODES) * RUNS,
        "ok": sum(1 for mode in MODES if rows[mode]["returncode"] == 0),
        "failed": [mode for mode in MODES if rows[mode]["returncode"] != 0],
        "identical_all": sum(1 for mode in MODES if rows[mode]["identical_runs"] == RUNS),
    }
    return rows, summary


def main() -> None:
    before_code = BEFORE.read_text(encoding="utf-8")
    after_code = AFTER.read_text(encoding="utf-8")
    noresolve_code = AFTER_NORESOLVE.read_text(encoding="utf-8")
    before_lines = before_code.splitlines()
    after_lines = after_code.splitlines()
    noresolve_lines = noresolve_code.splitlines()
    diff_lines = [index for index, (a, b) in enumerate(zip(before_lines, after_lines), 1) if a != b]
    noresolve_diff = [index for index, (a, b) in enumerate(zip(before_lines, noresolve_lines), 1)
                      if a != b]
    if len(before_lines) != len(after_lines) or len(diff_lines) != 1:
        raise SystemExit(f"the snippets must differ on exactly one line: {diff_lines}")
    if len(noresolve_lines) != len(before_lines) or len(noresolve_diff) != 1:
        raise SystemExit(f"the no-resolve snippet differs oddly: {noresolve_diff}")
    rows = {"before": {}, "after": {}}
    for mode in MODES:
        rows["before"][mode] = run_mode(before_code, mode)
        rows["after"][mode] = run_mode(after_code, mode)
    summary = {
        "modes": len(MODES),
        "runs_each": RUNS,
        "total_runs": len(MODES) * 2 * RUNS,
        "before_ok": sum(1 for m in MODES if rows["before"][m]["returncode"] == 0),
        "after_ok": sum(1 for m in MODES if rows["after"][m]["returncode"] == 0),
        "identical_all": sum(1 for layout_name in rows for m in MODES
                             if rows[layout_name][m]["identical_runs"] == RUNS),
    }
    record = {
        "meta": {"python": platform.python_version(), "runs_each": RUNS,
                 "modes": len(MODES), "total_lines": len(before_lines),
                 "diff_lines": diff_lines, "content": CONTENT.strip(),
                 "uid": os.getuid(), "euid": os.geteuid(),
                 "before_sha256": hashlib.sha256(before_code.encode()).hexdigest(),
                 "after_sha256": hashlib.sha256(after_code.encode()).hexdigest(),
                 "noresolve_sha256": hashlib.sha256(noresolve_code.encode()).hexdigest(),
                 "compare": {"before": "project/read.py", "after": "project/read.py"},
                 "summary": summary},
        "files": {"before": {"source": "snippet_before.py", "lines": before_lines},
                  "after": {"source": "snippet_after.py", "lines": after_lines},
                  "after_noresolve": {"source": "snippet_after_noresolve.py",
                                      "lines": noresolve_lines}},
        "modes": {m: {"cwd": CWD_LABELS[MODES[m]["cwd"]], "argv": MODES[m]["argv"],
                      "links": MODES[m]["links"]} for m in MODES},
        "rows": rows, "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=1))
    for layout_name in ("before", "after"):
        for mode in MODES:
            row = rows[layout_name][mode]
            print(f"{layout_name:6} {mode:20} rc={row['returncode']} stdout={row['stdout']!r} "
                  f"stderr={row['stderr_last']!r} identical={row['identical_runs']}/{RUNS}")

    noresolve_rows, noresolve_summary = layout(noresolve_code)
    noresolve_record = {
        "meta": {"python": platform.python_version(), "runs_each": RUNS,
                 "modes": len(MODES), "total_lines": len(noresolve_lines),
                 "diff_lines": noresolve_diff, "uid": os.getuid(), "euid": os.geteuid(),
                 "snippet": "snippet_after_noresolve.py",
                 "noresolve_sha256": hashlib.sha256(noresolve_code.encode()).hexdigest(),
                 "summary": noresolve_summary},
        "modes": {m: {"cwd": CWD_LABELS[MODES[m]["cwd"]], "argv": MODES[m]["argv"],
                      "links": MODES[m]["links"]} for m in MODES},
        "rows": noresolve_rows, "summary": noresolve_summary,
    }
    OUT_NORESOLVE.write_text(json.dumps(noresolve_record, ensure_ascii=False, indent=1) + "\n",
                             encoding="utf-8")
    print(json.dumps({"noresolve": noresolve_summary}, indent=1))
    for mode in MODES:
        row = noresolve_rows[mode]
        print(f"nores  {mode:20} rc={row['returncode']} stdout={row['stdout']!r} "
              f"stderr={row['stderr_last']!r}")


if __name__ == "__main__":
    main()
