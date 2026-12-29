#!/usr/bin/env python3
"""What an outside caller sees before and after the deferred quick fix, five runs each.

The failing pair is `a.py` (`from b import B`) and `b.py` (`from a import A`). The quick fix
moves the import into `get_b()` in `a.py` and leaves `b.py` unchanged. Five entry commands run
against both versions in fresh temporary folders: `import a`, `from a import B`,
`from a import A`, `from a import get_b`, and `import a; print(a.get_b())`.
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
OUT = ROOT / "results" / "12_external.json"
sys.path.insert(0, str(ROOT / "sandbox"))

import importcycle  # noqa: E402

RUNS = 5

BEFORE_A = "from b import B\n\n\ndef A():\n    return 'A'\n"
AFTER_A = ("def A():\n    return 'A'\n\n\ndef get_b():\n    from b import B\n"
           "    return B()\n")
CYCLE_B = "from a import A\n\n\ndef B():\n    return 'B'\n"

LAYOUTS = {
    "before": {"a.py": BEFORE_A, "b.py": CYCLE_B},
    "after": {"a.py": AFTER_A, "b.py": CYCLE_B},
}

ENTRIES = {
    "import_a": ["-c", "import a"],
    "from_a_import_B": ["-c", "from a import B"],
    "from_a_import_A": ["-c", "from a import A"],
    "from_a_import_get_b": ["-c", "from a import get_b; print(callable(get_b))"],
    "call_get_b": ["-c", "import a; print(a.get_b())"],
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
        "partial": bool(parsed["partial"]) if parsed else False,
        "hint": "most likely due to a circular import" in first["stderr_last"],
    }


def main() -> None:
    rows: dict[str, dict[str, dict]] = {}
    for name, files in LAYOUTS.items():
        with tempfile.TemporaryDirectory(prefix=f"ic99-external-{name}-") as tmp:
            folder = pathlib.Path(tmp)
            for rel, content in files.items():
                (folder / rel).write_text(content, encoding="utf-8")
            rows[name] = {entry: run_row(name, entry, argv, folder)
                          for entry, argv in ENTRIES.items()}
        for entry, row in rows[name].items():
            print(f"{name:7} {entry:21} rc={row['returncode']} "
                  f"identical={row['identical_runs']}/5 out={row['stdout']!r:9} "
                  f"{row['stderr_last'][:78]!r}")

    every = [row for layout in rows.values() for row in layout.values()]
    summary = {
        "layouts": len(rows), "entries": len(ENTRIES), "runs_each": RUNS,
        "total_runs": len(every) * RUNS,
        "all_identical": sum(1 for row in every if row["identical_runs"] == RUNS),
        "before_external_B_rc": rows["before"]["from_a_import_B"]["returncode"],
        "after_external_B_rc": rows["after"]["from_a_import_B"]["returncode"],
        "after_external_B_kind": rows["after"]["from_a_import_B"]["kind"],
        "after_external_B_hint": bool(rows["after"]["from_a_import_B"]["hint"]),
        "after_import_a_rc": rows["after"]["import_a"]["returncode"],
        "after_external_get_b_rc": rows["after"]["from_a_import_get_b"]["returncode"],
        "after_call_get_b_rc": rows["after"]["call_get_b"]["returncode"],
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
