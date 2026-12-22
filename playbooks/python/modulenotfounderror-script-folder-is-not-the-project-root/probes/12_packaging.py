"""Two packaging shapes the first pass left unmeasured: zipapp and PEP 660 editable install.

    python3 probes/12_packaging.py     # 8 cells x 7 runs -> results/12_packaging.json

zipapp is built with the standard-library zipapp module from a package tree; the editable
install is a real `pip install -e` of a setuptools project into a venv. Each cell runs a
fresh process 7 times and reads the REPORT line it prints.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import subprocess
import sys
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "12_packaging.json"
RUNS = 7
PY = sys.executable
WORK = C.SCRATCH / "packaging"
EMPTY = WORK / "empty"
ELSE = WORK / "elsewhere"
ZIPSRC = WORK / "zipapp" / "src"
PYZ = WORK / "zipapp" / "app.pyz"
EDITPROJ = WORK / "editproj"
EDITVENV = WORK / "venv_edit"
EDIT_SITE: pathlib.Path | None = None
EDIT_PTH: pathlib.Path | None = None

ZIP_MAIN = '''import json, sys
try:
    import app
    from app import config
except Exception as exc:
    ok, error, module_file = False, f"{type(exc).__name__}: {exc}", None
else:
    ok, error, module_file = True, None, config.__file__
print("REPORT\\t" + json.dumps({"ok": ok, "error": error, "module_file": module_file,
      "sys_path0": sys.path[0] if sys.path else None, "sys_path": list(sys.path),
      "sys_path_len": len(sys.path), "package": __package__,
      "inside_archive": __file__}))
'''

EDIT_CODE = '''import sys, json
try:
    import editapp
    from editapp import config
except Exception as exc:
    ok, error, module_file, config_file = False, f"{type(exc).__name__}: {exc}", None, None
else:
    ok, error, module_file, config_file = True, None, editapp.__file__, config.__file__
print("REPORT\\t" + json.dumps({"ok": ok, "error": error, "module_file": module_file,
      "config_file": config_file, "sys_path0": sys.path[0] if sys.path else None,
      "sys_path": list(sys.path), "sys_path_len": len(sys.path), "package": __package__,
      "meta_path": [getattr(f, "__name__", type(f).__name__) for f in sys.meta_path]}))
'''


def build() -> dict:
    if WORK.exists():
        shutil.rmtree(WORK)
    for path in (EMPTY, ELSE, ZIPSRC / "app"):
        path.mkdir(parents=True, exist_ok=True)
    (ZIPSRC / "__main__.py").write_text(ZIP_MAIN, encoding="utf-8")
    (ZIPSRC / "app" / "__init__.py").write_text('VALUE = "zipapp"\n', encoding="utf-8")
    (ZIPSRC / "app" / "config.py").write_text('NAME = "zipapp"\n', encoding="utf-8")
    (ZIPSRC / "app" / "main.py").write_text(ZIP_MAIN, encoding="utf-8")
    import zipapp
    zipapp.create_archive(str(ZIPSRC), target=str(PYZ),
                          interpreter="/usr/bin/env python3")
    PYZ.chmod(0o755)

    (EDITPROJ / "editapp").mkdir(parents=True, exist_ok=True)
    (EDITPROJ / "pyproject.toml").write_text(
        "[build-system]\nrequires = [\"setuptools>=61\"]\n"
        "build-backend = \"setuptools.build_meta\"\n\n"
        "[project]\nname = \"editdemo\"\nversion = \"0.1.0\"\n\n"
        "[tool.setuptools]\npackages = [\"editapp\"]\n", encoding="utf-8")
    (EDITPROJ / "editapp" / "__init__.py").write_text('VALUE = "editable"\n', encoding="utf-8")
    (EDITPROJ / "editapp" / "config.py").write_text('NAME = "editable"\n', encoding="utf-8")
    (EDITPROJ / "editapp" / "main.py").write_text(
        "from editapp import config\nprint(config.NAME)\n", encoding="utf-8")
    global EDIT_SITE, EDIT_PTH
    subprocess.run([PY, "-m", "venv", str(EDITVENV)], check=True, capture_output=True,
                   timeout=180)
    done = subprocess.run([str(EDITVENV / "bin" / "python"), "-m", "pip", "install",
                           "--quiet", "--disable-pip-version-check", "-e", str(EDITPROJ)],
                          check=True, capture_output=True, text=True, timeout=300)
    EDIT_SITE = next((EDITVENV / "lib").glob("python*/site-packages"))
    EDIT_PTH = EDIT_SITE / "__editable__.editdemo-0.1.0.pth"
    return {"pip_out": done.stdout[-300:]}


def classify(entry: str | None) -> str:
    if entry is None:
        return "none"
    if entry == "":
        return "cwd (empty string)"
    path = pathlib.Path(entry)
    if path == PYZ:
        return "zipapp archive (app.pyz)"
    if path == EDITPROJ:
        return "project root"
    if "site-packages" in entry:
        return "site-packages"
    if entry.endswith("python312.zip"):
        return "python312.zip"
    if entry.endswith("/python3.12"):
        return "stdlib"
    if entry.endswith("/lib-dynload"):
        return "lib-dynload"
    return entry.replace(str(WORK), "<work>")


def norm(text: str | None) -> str | None:
    if text is None:
        return None
    out = text.replace(str(WORK), "<work>")
    out = out.replace(str(EDITPROJ), "<editproj>")
    out = out.replace(str(PYZ), "<app.pyz>")
    out = out.replace(sys.executable, "<python>")
    return out


def arg_text(argv: list[str]) -> list[str]:
    out = []
    for arg in argv:
        if arg in (EDIT_CODE, ZIP_MAIN):
            out.append("<report code>")
        elif arg.startswith(str(WORK)):
            out.append(arg.replace(str(WORK), "<work>"))
        elif arg == PY:
            out.append("<python>")
        else:
            out.append(arg)
    return out


def cells() -> list[dict]:
    venv_python = EDITVENV / "bin" / "python"
    return [
        {"name": "zipapp_run_direct", "cwd": ELSE, "argv": [str(PYZ)],
         "what": "the zipapp executed directly (shebang), from another directory"},
        {"name": "zipapp_python_explicit", "cwd": EMPTY, "argv": [PY, str(PYZ)],
         "what": "python app.pyz (the archive path is passed as the script)"},
        {"name": "zipapp_pythonpath_m", "cwd": EMPTY,
         "argv": [PY, "-m", "app.main"], "env": {"PYTHONPATH": str(PYZ)},
         "what": "PYTHONPATH=app.pyz python -m app.main"},
        {"name": "editable_import_other_cwd", "cwd": ELSE,
         "argv": [str(venv_python), "-c", EDIT_CODE],
         "what": "venv python -c 'import editapp' from another directory after pip install -e"},
        {"name": "editable_import_project_cwd", "cwd": EDITPROJ,
         "argv": [str(venv_python), "-c", EDIT_CODE],
         "what": "the same import with the project directory as the working directory"},
        {"name": "editable_isolated_i", "cwd": ELSE,
         "argv": [str(venv_python), "-I", "-c", EDIT_CODE],
         "what": "venv python -I -c 'import editapp': isolated mode still processes site"},
        {"name": "editable_with_S", "cwd": ELSE,
         "argv": [str(venv_python), "-S", "-c", "import editapp"],
         "what": "venv python -S -c 'import editapp': site skipped, so no editable finder"},
        {"name": "editable_without_pth", "cwd": ELSE,
         "argv": [str(venv_python), "-c", EDIT_CODE], "hide_pth": True,
         "what": "the same venv with __editable__.editdemo-0.1.0.pth moved aside: the finder "
                 "file is still in site-packages but nothing imports it"},
    ]


def one(cell: dict) -> dict:
    runs = []
    for _ in range(RUNS):
        hidden = None
        if cell.get("hide_pth") and EDIT_PTH is not None:
            hidden = EDIT_PTH.with_suffix(".pth.bak")
            EDIT_PTH.rename(hidden)
        try:
            done = C.run_command(cell["argv"], cell["cwd"], cell.get("env"))
        finally:
            if hidden is not None:
                hidden.rename(EDIT_PTH)
        report = {}
        for line in done["stdout"].splitlines():
            if line.startswith("REPORT\t"):
                report = json.loads(line.split("\t", 1)[1])
        stderr_lines = [line for line in done["stderr"].splitlines() if line.strip()]
        runs.append({
            "rc": done["rc"],
            "ok": report.get("ok"),
            "error": norm(report.get("error") or (stderr_lines[-1] if stderr_lines else None)),
            "module_file": norm(report.get("module_file")),
            "config_file": norm(report.get("config_file")),
            "sys_path0": norm(report.get("sys_path0")),
            "sys_path0_kind": classify(report.get("sys_path0")),
            "sys_path": [norm(entry) for entry in report.get("sys_path", [])],
            "sys_path_kinds": [classify(entry) for entry in report.get("sys_path", [])],
            "sys_path_len": report.get("sys_path_len"),
            "package": report.get("package"),
            "meta_path": report.get("meta_path"),
            "inside_archive": norm(report.get("inside_archive")),
        })
    keys = ("rc", "ok", "error", "module_file", "config_file", "sys_path0", "sys_path0_kind",
            "sys_path_kinds", "sys_path_len", "package", "meta_path", "inside_archive")
    signatures = {json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in runs}
    first = runs[0]
    return {"name": cell["name"], "what": cell["what"],
            "argv": arg_text(cell["argv"]),
            "cwd": str(cell["cwd"]).replace(str(WORK), "<work>"),
            "env": {k: norm(v) for k, v in (cell.get("env") or {}).items()},
            "runs": RUNS, "identical_runs": RUNS if len(signatures) == 1 else 0,
            **{k: first[k] for k in keys},
            "sys_path": first["sys_path"]}


def packaging_meta() -> dict:
    sys.path.insert(0, str(HERE.parent / "sandbox"))
    import pathdoctor  # noqa: E402
    site = next((EDITVENV / "lib").glob("python*/site-packages"))
    editable_files = []
    for path in sorted(site.glob("*editable*")):
        entry = {"name": path.name, "bytes": path.stat().st_size}
        if path.suffix == ".pth":
            content = path.read_text(encoding="utf-8")
            entry["lines"] = content.splitlines()
            entry["parsed"] = pathdoctor.read_pth(str(path))
        editable_files.append(entry)
    pip_version = subprocess.run(
        [str(EDITVENV / "bin" / "python"), "-c",
         "import importlib.metadata as m; print(m.version('pip'))"],
        capture_output=True, text=True, check=True).stdout.split()
    with zipfile.ZipFile(PYZ) as archive:
        names = sorted(archive.namelist())
    return {
        "zipapp": {"bytes": PYZ.stat().st_size,
                   "sha256": hashlib.sha256(PYZ.read_bytes()).hexdigest(),
                   "names": names, "interpreter": "/usr/bin/env python3",
                   "built_with": "zipapp.create_archive (stdlib)"},
        "editable": {"files": editable_files,
                     "pip": pip_version[0],
                     "installed_with": "pip install -e . (setuptools.build_meta, PEP 660; "
                                       "build backend in an isolated build env)",
                     "site_packages": str(site).replace(str(WORK), "<work>")},
        "python": sys.version.split()[0],
    }


def main() -> None:
    build()
    records = {}
    for cell in cells():
        record = one(cell)
        records[cell["name"]] = record
        print(f"{cell['name']:30} rc={record['rc']} ok={record['ok']} "
              f"path0={record['sys_path0_kind']:26} identical={record['identical_runs']}/{RUNS} "
              f"{record['error'] or ''}")
    payload = {
        "meta": {"runs_each": RUNS, "cells": len(records), "runs_total": len(records) * RUNS,
                 **packaging_meta()},
        "cells": records,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"cells={len(records)}")
    for entry in payload["meta"]["editable"]["files"]:
        if "parsed" in entry:
            print("editable pth:", entry["name"], entry["parsed"])


if __name__ == "__main__":
    main()
