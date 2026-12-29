#!/usr/bin/env python3
"""The quick fix under three entry orders, five runs each: before, deferred, below-definition.

Seven layouts are each started three ways — `python -c "import a"`, `python a.py` and
`python -c "import b"` — five times in a fresh temporary folder. The last four layouts put a
base class (`class B(A)`) or a decorator (`@register`) in b.py so that b.py uses A while it
loads, to separate "b.py needs A at load time" from "which file is loaded first".
"""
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
OUT = ROOT / "results" / "09_entry.json"
sys.path.insert(0, str(ROOT / "sandbox"))

import importcycle  # noqa: E402

RUNS = 5

CYCLE_A = "from b import B\n\n\ndef A():\n    return 'A'\n"
CYCLE_B = "from a import A\n\n\ndef B():\n    return 'B'\n"
DEFERRED_A = ("def A():\n    return 'A'\n\n\ndef get_b():\n    from b import B\n"
              "    return B()\n")
BOTTOM_A = "def A():\n    return 'A'\n\n\nfrom b import B\n"
SUB_BOTTOM_A = "class A:\n    pass\n\n\nfrom b import B\n"
SUB_DEFERRED_A = ("class A:\n    pass\n\n\ndef get_b():\n    from b import B\n"
                  "    return B\n")
SUB_B = "from a import A\n\n\nclass B(A):\n    pass\n"
REG_BOTTOM_A = "def register(fn):\n    return fn\n\n\nfrom b import B\n"
REG_DEFERRED_A = ("def register(fn):\n    return fn\n\n\ndef get_b():\n"
                  "    from b import B\n    return B\n")
REG_B = "from a import register\n\n\n@register\ndef B():\n    return 'B'\n"

LAYOUTS = {
    "before": {"a.py": CYCLE_A, "b.py": CYCLE_B},
    "deferred": {"a.py": DEFERRED_A, "b.py": CYCLE_B},
    "bottom": {"a.py": BOTTOM_A, "b.py": CYCLE_B},
    "subclass_bottom": {"a.py": SUB_BOTTOM_A, "b.py": SUB_B},
    "subclass_deferred": {"a.py": SUB_DEFERRED_A, "b.py": SUB_B},
    "decorator_bottom": {"a.py": REG_BOTTOM_A, "b.py": REG_B},
    "decorator_deferred": {"a.py": REG_DEFERRED_A, "b.py": REG_B},
}

ENTRIES = {
    "import_a": ["-c", "import a"],
    "run_a": ["a.py"],
    "import_b": ["-c", "import b"],
}


def run_row(name: str, entry: str, argv: list[str], folder: pathlib.Path) -> dict:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.pop("PYTHONPATH", None)
    runs = []
    for _ in range(RUNS):
        done = subprocess.run([sys.executable, *argv], cwd=folder,
                              capture_output=True, text=True, timeout=60, env=env)
        for cache in folder.rglob("__pycache__"):
            shutil.rmtree(cache, ignore_errors=True)
        lines = [line for line in done.stderr.splitlines() if line.strip()]
        runs.append({"returncode": done.returncode, "stdout": done.stdout.strip(),
                     "stderr_last": lines[-1] if lines else ""})
    keys = [json.dumps(row, sort_keys=True) for row in runs]
    first = runs[0]
    parsed = None
    if first["returncode"] != 0 and first["stderr_last"]:
        try:
            parsed = importcycle.parse_error(first["stderr_last"])
        except ValueError:
            parsed = None
    return {
        "name": name, "entry": entry, "argv": argv,
        "returncode": first["returncode"], "stdout": first["stdout"],
        "stderr_last": first["stderr_last"], "identical_runs": keys.count(keys[0]),
        "failed": first["returncode"] != 0,
        "error_class": parsed["exc"] if parsed else "",
        "kind": parsed["kind"] if parsed else "none",
        "attr_name": parsed["name"] if parsed else None,
        "module": parsed["module"] if parsed else None,
        "hint": "most likely due to a circular import" in first["stderr_last"],
    }


def main() -> None:
    rows: dict[str, dict[str, dict]] = {}
    for name, files in LAYOUTS.items():
        with tempfile.TemporaryDirectory(prefix=f"ic99-{name}-") as tmp:
            folder = pathlib.Path(tmp)
            for rel, content in files.items():
                (folder / rel).write_text(content, encoding="utf-8")
            rows[name] = {entry: run_row(name, entry, argv, folder)
                          for entry, argv in ENTRIES.items()}
        for entry, row in rows[name].items():
            print(f"{name:19} {entry:9} rc={row['returncode']} "
                  f"identical={row['identical_runs']}/5 {row['stderr_last'][:70]!r}")

    def passed(layout: str) -> int:
        return sum(1 for row in rows[layout].values() if row["returncode"] == 0)

    def failed(layout: str) -> int:
        return sum(1 for row in rows[layout].values() if row["returncode"] != 0)

    every = [row for layout in rows.values() for row in layout.values()]
    summary = {
        "layouts": len(rows), "entries": len(ENTRIES), "runs_each": RUNS,
        "total_runs": len(every) * RUNS,
        "all_identical": sum(1 for row in every if row["identical_runs"] == RUNS),
        "before_failed": failed("before"),
        "deferred_passed": passed("deferred"),
        "bottom_passed": passed("bottom"),
        "subclass_bottom_passed": passed("subclass_bottom"),
        "subclass_deferred_passed": passed("subclass_deferred"),
        "decorator_bottom_passed": passed("decorator_bottom"),
        "decorator_deferred_passed": passed("decorator_deferred"),
    }
    record = {
        "meta": {"python": sys.version.split()[0], "runs_each": RUNS,
                 "layouts": len(LAYOUTS), "entries": len(ENTRIES)},
        "entries": {entry: argv for entry, argv in ENTRIES.items()},
        "rows": rows,
        "summary": summary,
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("summary:", json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
