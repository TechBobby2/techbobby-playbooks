"""__pycache__ invalidation: after an edit whose mtime was preserved, which value runs?

    python3 probes/05_pycache.py     # 12 cells x 7 runs -> results/05_pycache.json

Each run rebuilds scratch/pycwork from scratch, warms the cache as the cell needs, edits
app/__init__.py, restores or keeps its mtime, runs `python -m app`, and records the VALUE
the process printed and the bytecode header before and after.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "05_pycache.json"
RUNS = 7
WORK = C.SCRATCH / "pycwork"
APP = WORK / "app"
PY = sys.executable
V1 = 'VALUE = "v1"\n'
V2 = 'VALUE = "v2"\n'
V2_LONG = 'VALUE = "version-2"\n'
MAIN2 = 'from app import VALUE\nprint("VALUE " + VALUE)\n'


def pyc_path() -> pathlib.Path | None:
    cache = APP / "__pycache__"
    if not cache.exists():
        return None
    found = sorted(cache.glob("__init__*.pyc"))
    return found[0] if found else None


def info() -> dict:
    path = pyc_path()
    if path is None:
        return {"exists": False, "sha256": None, "mtime_ns": None, "header": None}
    data = path.read_bytes()
    return {"exists": True, "name": path.name, "sha256": hashlib.sha256(data).hexdigest(),
            "mtime_ns": path.stat().st_mtime_ns, "bytes": len(data),
            "header": C.pyc_header(path)}


def setup() -> pathlib.Path:
    if WORK.exists():
        for path in WORK.rglob("*"):
            try:
                path.chmod(0o755 if path.is_dir() else 0o644)
            except OSError:
                pass
        shutil.rmtree(WORK)
    APP.mkdir(parents=True)
    (APP / "__init__.py").write_text(V1)
    (APP / "__main__.py").write_text(MAIN2)
    return APP / "__init__.py"


def run_module(env: dict | None = None) -> dict:
    done = subprocess.run([PY, "-m", "app"], cwd=str(WORK), capture_output=True, text=True,
                          env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(WORK),
                               "LANG": "C.UTF-8", **(env or {})}, timeout=60)
    value = None
    for line in done.stdout.splitlines():
        if line.startswith("VALUE "):
            value = line.split(" ", 1)[1].strip()
    stderr_lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
    return {"rc": done.returncode, "value": value,
            "error": stderr_lines[-1] if stderr_lines else None}


def scenario(cell: dict) -> dict:
    source = setup()
    comp = cell.get("precompile")
    if comp:
        subprocess.run([PY, "-c",
                        "import py_compile, sys; py_compile.compile(sys.argv[1], "
                        "invalidation_mode=getattr(py_compile.PycInvalidationMode, sys.argv[2]))",
                        str(source), comp], check=True, capture_output=True, cwd=str(WORK))
    if cell.get("warm"):
        run_module()
    before = info()
    stat = source.stat()
    old_mtime = stat.st_mtime
    if cell.get("edit"):
        source.write_text(cell["edit"])
        mode = cell.get("mtime")
        if mode == "restore":
            os.utime(source, (old_mtime, old_mtime))
        elif mode == "same_second":
            os.utime(source, (old_mtime, int(old_mtime) + 0.9))
        elif mode == "plus2s":
            os.utime(source, (old_mtime, old_mtime + 2.0))
    if cell.get("readonly_cache"):
        path = pyc_path()
        if path is not None:
            path.unlink()
        (APP / "__pycache__").chmod(0o555)
    if cell.get("delete_init"):
        source.unlink()
    if cell.get("delete_main"):
        (APP / "__main__.py").unlink()
    if cell.get("legacy_pyc"):
        path = pyc_path()
        (APP / "__init__.pyc").write_bytes(path.read_bytes())
        source.unlink()
    result = run_module(cell.get("env"))
    after = info()
    if cell.get("readonly_cache"):
        (APP / "__pycache__").chmod(0o755)
    rewritten = (not before["exists"] and after["exists"]) or (
        before["exists"] and after["exists"] and
        (before["sha256"] != after["sha256"] or before["mtime_ns"] != after["mtime_ns"]))
    cache_dir_exists = (APP / "__pycache__").exists()
    return {
        "rc": result["rc"], "value": result["value"], "error": result["error"],
        "source_size": source.stat().st_size if source.exists() else 0,
        "source_mtime_mode": cell.get("mtime"),
        "pyc_before_exists": before["exists"],
        "pyc_after_exists": after["exists"],
        "pyc_before_mode": before["header"]["mode"] if before.get("header") else None,
        "pyc_after_mode": after["header"]["mode"] if after.get("header") else None,
        "pyc_after_flags": after["header"]["flags"] if after.get("header") else None,
        "pyc_after_header": after["header"]["header_hex"] if after.get("header") else None,
        "pyc_rewritten": rewritten,
        "pycache_dir_exists": cache_dir_exists,
    }


def cells() -> list[dict]:
    return [
        {"name": "cold_no_pyc", "precompile": None, "warm": False, "edit": None,
         "what": "no bytecode yet: source is compiled and app/__pycache__ is written"},
        {"name": "warm_match", "warm": True, "edit": None,
         "what": "warm bytecode, unchanged source: loaded, not rewritten"},
        {"name": "edit_new_mtime", "warm": True, "edit": V2, "mtime": "plus2s",
         "what": "same-size edit, mtime two seconds later: timestamp check sees the change"},
        {"name": "edit_same_second", "warm": True, "edit": V2, "mtime": "same_second",
         "what": "same-size edit in the same whole second as the cache: header stores int seconds"},
        {"name": "edit_old_mtime_same_size", "warm": True, "edit": V2, "mtime": "restore",
         "what": "same-size edit with the old mtime restored: timestamp+size still match"},
        {"name": "edit_old_mtime_new_size", "warm": True, "edit": V2_LONG, "mtime": "restore",
         "what": "longer edit with the old mtime restored: size differs, so recompiled"},
        {"name": "checked_hash_old_mtime", "precompile": "CHECKED_HASH", "edit": V2,
         "mtime": "restore",
         "what": "checked-hash bytecode before a same-size edit with the old mtime"},
        {"name": "unchecked_hash_old_mtime", "precompile": "UNCHECKED_HASH", "edit": V2,
         "mtime": "restore",
         "what": "unchecked-hash bytecode before a same-size edit with the old mtime"},
        {"name": "readonly_pycache", "warm": True, "edit": None, "readonly_cache": True,
         "what": "app/__pycache__ chmod 555 after deleting the pyc: import from source"},
        {"name": "dont_write_bytecode", "warm": False, "edit": None,
         "env": {"PYTHONDONTWRITEBYTECODE": "1"},
         "what": "PYTHONDONTWRITEBYTECODE=1 on a cold tree: no cache is written"},
        {"name": "init_removed_namespace", "warm": True, "edit": None, "delete_init": True,
         "what": "__init__.py removed, __main__.py left: app becomes a namespace package"},
        {"name": "source_deleted_pyc_only", "warm": True, "edit": None, "delete_init": True,
         "delete_main": True,
         "what": "__init__.py and __main__.py removed, bytecode left in __pycache__: -m app"},
        {"name": "legacy_pyc_beside_source", "warm": True, "edit": None, "legacy_pyc": True,
         "what": "__init__.pyc copied beside the source, then __init__.py removed"},
    ]


def main() -> None:
    records = {}
    for cell in cells():
        runs = [scenario(cell) for _ in range(RUNS)]
        keys = ("rc", "value", "error", "pyc_before_exists", "pyc_after_exists",
                "pyc_after_mode", "pyc_rewritten", "pycache_dir_exists")
        signatures = {json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in runs}
        first = runs[0]
        record = {"name": cell["name"], "what": cell["what"],
                  "env": cell.get("env") or {}, "edit": "V2" if cell.get("edit") == V2 else
                  ("V2_LONG" if cell.get("edit") == V2_LONG else None),
                  "mtime": cell.get("mtime"),
                  "precompile": cell.get("precompile"),
                  "runs": RUNS, "identical_runs": RUNS if len(signatures) == 1 else 0,
                  **{k: first[k] for k in first if k != "name"}}
        records[cell["name"]] = record
        print(f"{cell['name']:26} value={str(record['value']):10} rc={record['rc']} "
              f"pyc_after={record['pyc_after_exists']}/{record['pyc_after_mode']} "
              f"rewritten={record['pyc_rewritten']} identical={record['identical_runs']}/{RUNS} "
              f"{record['error'] or ''}")
    payload = {"meta": {"runs_each": RUNS, "cells": len(records), "runs_total": len(records) * RUNS,
                        "python": sys.version.split()[0], "cache_tag": sys.implementation.cache_tag,
                        "v1": V1.strip(), "v2": V2.strip(), "v2_long": V2_LONG.strip()},
               "cells": records}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
