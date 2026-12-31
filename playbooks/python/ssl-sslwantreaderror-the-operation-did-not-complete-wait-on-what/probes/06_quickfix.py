#!/usr/bin/env python3
"""The Quick fix: Before, the data-already-waiting control, After and two total-wait variants."""
from __future__ import annotations

import json
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "06_quickfix.json"
SANDBOX = ROOT / "sandbox"
RUNS = 5
LAYOUTS = [
    ("before", "snippet_before.py"),
    ("before_ready", "snippet_before_ready.py"),
    ("after", "snippet_after.py"),
    ("select_loop", "snippet_select.py"),
    ("poll_loop", "snippet_poll.py"),
]


def run_once(script: pathlib.Path) -> dict:
    env = {"PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
    done = subprocess.run([sys.executable, str(script)], capture_output=True, text=True,
                          timeout=60, env=env, cwd=str(SANDBOX))
    stderr_lines = [line for line in done.stderr.splitlines() if line.strip()]
    return {
        "returncode": done.returncode,
        "stdout": done.stdout.strip(),
        "stderr_last": stderr_lines[-1] if stderr_lines else "",
        "stderr_lines": len(stderr_lines),
    }


def main() -> None:
    rows = {}
    for name, filename in LAYOUTS:
        runs = [run_once(SANDBOX / filename) for _ in range(RUNS)]
        keys = [json.dumps(row, sort_keys=True, ensure_ascii=False) for row in runs]
        first = dict(runs[0])
        first["identical_runs"] = keys.count(keys[0])
        first["file"] = filename
        first["lines"] = len((SANDBOX / filename).read_text().splitlines())
        rows[name] = first
    before = (SANDBOX / "snippet_before.py").read_text().splitlines()
    after = (SANDBOX / "snippet_after.py").read_text().splitlines()
    diff = [i + 1 for i, (a, b) in enumerate(zip(before, after)) if a != b]
    summary = {
        "layouts": len(LAYOUTS), "runs_each": RUNS, "total_runs": len(LAYOUTS) * RUNS,
        "before_rc": rows["before"]["returncode"],
        "before_identical": rows["before"]["identical_runs"],
        "before_ready_rc": rows["before_ready"]["returncode"],
        "after_rc": rows["after"]["returncode"],
        "after_identical": rows["after"]["identical_runs"],
        "select_rc": rows["select_loop"]["returncode"],
        "poll_rc": rows["poll_loop"]["returncode"],
        "changed_lines": diff,
        "changed_line": diff[0] if diff else 0,
        "total_lines": len(before),
        "before_error": rows["before"]["stderr_last"],
        "after_stdout": rows["after"]["stdout"],
        "identical_all": sum(1 for name, _ in LAYOUTS
                             if rows[name]["identical_runs"] == RUNS),
    }
    record = {"meta": {"python": platform.python_version(), "runs_each": RUNS,
                       "layouts": [name for name, _ in LAYOUTS], "changed_lines": diff,
                       "total_lines": len(before)},
              "order": [name for name, _ in LAYOUTS], "rows": rows, "summary": summary}
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for name, _ in LAYOUTS:
        row = rows[name]
        print(f"{name:13} rc={row['returncode']} lines={row['lines']} "
              f"out={row['stdout']!r} last={row['stderr_last']!r} "
              f"identical={row['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
