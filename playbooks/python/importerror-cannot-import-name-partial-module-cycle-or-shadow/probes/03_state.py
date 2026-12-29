#!/usr/bin/env python3
"""What sys.modules holds while a cycle is failing, and right after the failure."""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "results" / "03_state.json"
RUNS = 5

A = "from b import B\n\n\ndef A():\n    return 'A'\n"
B = "from a import A\n\n\ndef B():\n    return 'B'\n"

OBSERVE_FILES = {
    "a.py": A,
    "b.py": ("import sys\n\n_mod = sys.modules['a']\n"
             "print('initializing', getattr(_mod.__spec__, '_initializing', None))\n"
             "print('attrs', ','.join(sorted(k for k in vars(_mod) "
             "if not k.startswith('__'))) or '-')\n"
             "from a import A\n\n\ndef B():\n    return 'B'\n"),
}
OBSERVE_ARGV = ["-c", "import a"]

AFTER_FILES = {
    "a.py": A,
    "b.py": B,
    "main.py": (
        "import sys\n\n"
        "try:\n    import a\nexcept ImportError as first:\n"
        "    first_message = str(first)\n"
        "    print('class', type(first).__name__)\n"
        "    print('message', first_message.split(' (')[0])\n"
        "print('a_in', 'a' in sys.modules)\n"
        "print('b_in', 'b' in sys.modules)\n"
        "try:\n    import a\nexcept ImportError as second:\n"
        "    print('again', type(second).__name__)\n"
        "    print('same_message', str(second) == first_message)\n"
        "print('still_a_in', 'a' in sys.modules)\n"
    ),
}
AFTER_ARGV = ["main.py"]

SUCCESS_FILES = {
    "a.py": "import b\n\n\ndef A():\n    return 'A'\n",
    "b.py": "import a\n\n\ndef B():\n    return 'B'\n",
    "main.py": ("import a\nprint('a_initializing', a.__spec__._initializing)\n"
                "print('b_initializing', a.b.__spec__._initializing)\n"
                "print('a_in', 'a' in __import__('sys').modules)\n"),
}
SUCCESS_ARGV = ["main.py"]


def run_scenario(files: dict[str, str], argv: list[str]) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    rows = []
    with tempfile.TemporaryDirectory(prefix="ic99-state-") as tmp:
        folder = pathlib.Path(tmp)
        for rel, content in files.items():
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        for _ in range(RUNS):
            done = subprocess.run([sys.executable, *argv], cwd=folder,
                                  capture_output=True, text=True, timeout=60, env=env)
            rows.append({"returncode": done.returncode, "stdout": done.stdout.strip(),
                         "stderr_last": (done.stderr.strip().splitlines() or [""])[-1]})
    keys = [json.dumps(row, sort_keys=True) for row in rows]
    lines = rows[0]["stdout"].splitlines()
    fields = {}
    for line in lines:
        if " " in line:
            key, value = line.split(" ", 1)
            fields[key] = value
    return {"returncode": rows[0]["returncode"], "stdout_lines": lines,
            "fields": fields, "identical_runs": keys.count(keys[0])}


def main() -> None:
    record = {
        "meta": {"runs_each": RUNS, "python": sys.version.split()[0]},
        "observe": run_scenario(OBSERVE_FILES, OBSERVE_ARGV),
        "after_failure": run_scenario(AFTER_FILES, AFTER_ARGV),
        "after_success": run_scenario(SUCCESS_FILES, SUCCESS_ARGV),
    }
    record["observe"]["initializing"] = record["observe"]["fields"].get("initializing")
    record["observe"]["attrs"] = record["observe"]["fields"].get("attrs")
    record["after_failure"]["a_in_sysmodules"] = record["after_failure"]["fields"].get("a_in")
    record["after_failure"]["b_in_sysmodules"] = record["after_failure"]["fields"].get("b_in")
    record["after_failure"]["same_message"] = record["after_failure"]["fields"].get("same_message")
    record["after_success"]["a_initializing"] = record["after_success"]["fields"].get("a_initializing")
    record["after_success"]["b_initializing"] = record["after_success"]["fields"].get("b_initializing")
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for key in ("observe", "after_failure", "after_success"):
        print(key, record[key]["returncode"], record[key]["stdout_lines"],
              f"{record[key]['identical_runs']}/5")


if __name__ == "__main__":
    main()
