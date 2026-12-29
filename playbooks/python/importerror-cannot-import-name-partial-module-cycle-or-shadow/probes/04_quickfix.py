#!/usr/bin/env python3
"""The five shell checks and the quick-fix Before/After snippets, five runs each."""
from __future__ import annotations

import json
import pathlib
import subprocess

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "04_quickfix.json"
SNIP_OUT = ROOT / "results" / "04_snippets.json"
SANDBOX = ROOT / "sandbox"
RUNS = 5

COMMANDS = [
    ["python3", "-c", "import typing; print(typing.TYPE_CHECKING)"],
    ["python3", "importcycle.py", "--text",
     "ImportError: cannot import name 'A' from partially initialized module 'a' "
     "(most likely due to a circular import) (/app/a.py)", "--json"],
    ["python3", "importcycle.py", "--graph", "demo/cycle"],
    ["python3", "importcycle.py", "--graph", "demo/chain"],
    ["python3", "-c", "import importcycle; print(importcycle.classify("
     "\"AttributeError: partially initialized module 'a' has no attribute 'A' "
     "(most likely due to a circular import)\"))"],
]


def run(args: list[str]) -> dict:
    done = subprocess.run(args, cwd=SANDBOX, capture_output=True, text=True, timeout=60)
    stderr_lines = [line for line in done.stderr.strip().splitlines() if line.strip()]
    stdout_lines = [line for line in done.stdout.strip().splitlines() if line.strip()]
    return {"returncode": done.returncode, "stdout": done.stdout.strip(),
            "stderr_last": stderr_lines[-1] if stderr_lines else "",
            "stderr_lines": len(stderr_lines), "stdout_lines": stdout_lines}


def main() -> None:
    record = {"meta": {"commands": len(COMMANDS), "runs_each": RUNS}, "commands": []}
    for index, args in enumerate(COMMANDS, start=1):
        runs = [run(args) for _ in range(RUNS)]
        keys = [json.dumps({k: r[k] for k in ("returncode", "stdout", "stderr_last")},
                           sort_keys=True) for r in runs]
        first = runs[0]
        record["commands"].append({
            "index": index, "args": args, "returncode": first["returncode"],
            "stdout": first["stdout"], "stderr_last": first["stderr_last"],
            "output_first_line": first["stdout"].splitlines()[0] if first["stdout"] else "",
            "identical_runs": keys.count(keys[0]),
        })
        print(index, first["returncode"], repr(first["stdout"][:110]), f"{keys.count(keys[0])}/5")

    snippets = {"meta": {"files": 2, "runs_each": RUNS}, "files": {}}
    before_lines = (SANDBOX / "snippet_before.py").read_text().splitlines()
    after_lines = (SANDBOX / "snippet_after.py").read_text().splitlines()
    diff_lines = [i + 1 for i, (a, b) in enumerate(zip(before_lines, after_lines)) if a != b]
    snippets["meta"].update({
        "total_lines": len(before_lines),
        "before_lines": len(before_lines),
        "after_lines": len(after_lines),
        "diff_lines": diff_lines,
        "compare": {"before": before_lines[diff_lines[0] - 1].strip(),
                    "after": after_lines[diff_lines[0] - 1].strip()},
    })
    for name in ("before", "after"):
        runs = [run(["python3", f"snippet_{name}.py"]) for _ in range(RUNS)]
        keys = [json.dumps({k: r[k] for k in ("returncode", "stdout", "stderr_last")},
                           sort_keys=True) for r in runs]
        first = runs[0]
        snippets["files"][name] = {
            "returncode": first["returncode"], "stdout": first["stdout"],
            "stdout_lines": first["stdout_lines"],
            "stdout_lines_count": len(first["stdout_lines"]),
            "stderr_last": first["stderr_last"], "stderr_lines": first["stderr_lines"],
            "identical_runs": keys.count(keys[0]),
        }
        print(name, first["returncode"], repr(first["stdout"][:60]),
              repr(first["stderr_last"][:90]), f"{keys.count(keys[0])}/5")
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    SNIP_OUT.write_text(json.dumps(snippets, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")


if __name__ == "__main__":
    main()
