#!/usr/bin/env python3
"""Which module a cycle error names when the entry point is outside the cycle.

Two layouts put a module outside the cycle in front: `main.py` imports `x`, and `x.py`
imports one side of the from-import pair (`a.py` in the first layout, `b.py` in the second).
Each layout is started three ways — `python main.py`, `python -c "import x"` and
`python -c "import a"` or `"import b"` — five runs each in a fresh temporary folder.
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
OUT = ROOT / "results" / "13_first_loaded.json"
sys.path.insert(0, str(ROOT / "sandbox"))

import importcycle  # noqa: E402

RUNS = 5

CYCLE_A = "from b import B\n\n\ndef A():\n    return 'A'\n"
CYCLE_B = "from a import A\n\n\ndef B():\n    return 'B'\n"

LAYOUTS = {
    "chain_from_a": {
        "files": {"main.py": "import x\n", "x.py": "import a\nX = 1\n",
                  "a.py": CYCLE_A, "b.py": CYCLE_B},
        "entries": {"run_main": ["main.py"], "import_x": ["-c", "import x"],
                    "import_a": ["-c", "import a"]},
    },
    "chain_from_b": {
        "files": {"main.py": "import x\n", "x.py": "import b\nX = 1\n",
                  "a.py": CYCLE_A, "b.py": CYCLE_B},
        "entries": {"run_main": ["main.py"], "import_x": ["-c", "import x"],
                    "import_b": ["-c", "import b"]},
    },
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
        "path": parsed["path"] if parsed else None,
        "hint": "most likely due to a circular import" in first["stderr_last"],
    }


def main() -> None:
    rows: dict[str, dict[str, dict]] = {}
    for name, spec in LAYOUTS.items():
        with tempfile.TemporaryDirectory(prefix=f"ic99-first-{name}-") as tmp:
            folder = pathlib.Path(tmp)
            for rel, content in spec["files"].items():
                (folder / rel).write_text(content, encoding="utf-8")
            rows[name] = {entry: run_row(name, entry, argv, folder)
                          for entry, argv in spec["entries"].items()}
        for entry, row in rows[name].items():
            print(f"{name:13} {entry:10} rc={row['returncode']} "
                  f"identical={row['identical_runs']}/5 name={row['attr_name']} "
                  f"module={row['module']} {row['stderr_last'][:72]!r}")

    every = [row for layout in rows.values() for row in layout.values()]
    record = {
        "meta": {"python": sys.version.split()[0], "runs_each": RUNS,
                 "layouts": len(LAYOUTS), "entries": len(every)},
        "rows": rows,
        "summary": {
            "layouts": len(rows), "rows": len(every),
            "all_identical": sum(1 for row in every if row["identical_runs"] == RUNS),
            "all_failed": sum(1 for row in every if row["failed"]),
        },
    }
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("summary:", json.dumps(record["summary"], sort_keys=True))


if __name__ == "__main__":
    main()
