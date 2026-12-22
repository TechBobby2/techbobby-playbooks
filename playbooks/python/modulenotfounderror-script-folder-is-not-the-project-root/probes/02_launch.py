"""The launch matrix: 21 ways to start the same project, 7 runs each.

    python3 probes/02_launch.py            # all 21 cells x 7 runs -> results/02_launch.json
    python3 probes/02_launch.py module_root  # named cells only, merged into the record

Each cell starts a fresh subprocess of CPython 3.12 against one fixture project that has
app/config.py and prints a REPORT JSON line before (and after) trying to import app.config.
"""
from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "02_launch.json"
RUNS = 7
PY = sys.executable

CODE_APP = '''import json, sys
try:
    from app import config
except Exception as exc:
    print("REPORT " + json.dumps({"sys_path0": sys.path[0] if sys.path else None, "sys_path": list(sys.path), "sys_path_len": len(sys.path), "package": None, "ok": False, "error": f"{type(exc).__name__}: {exc}", "error_type": type(exc).__name__, "module_file": None}))
else:
    print("REPORT " + json.dumps({"sys_path0": sys.path[0] if sys.path else None, "sys_path": list(sys.path), "sys_path_len": len(sys.path), "package": None, "ok": True, "error": None, "error_type": None, "module_file": config.__file__}))
'''

CODE_SRC = '''import json, sys
try:
    import srclib
except Exception as exc:
    print("REPORT " + json.dumps({"sys_path0": sys.path[0] if sys.path else None, "sys_path": list(sys.path), "sys_path_len": len(sys.path), "package": None, "ok": False, "error": f"{type(exc).__name__}: {exc}", "error_type": type(exc).__name__, "module_file": None}))
else:
    print("REPORT " + json.dumps({"sys_path0": sys.path[0] if sys.path else None, "sys_path": list(sys.path), "sys_path_len": len(sys.path), "package": None, "ok": True, "error": None, "error_type": None, "module_file": srclib.__file__}))
'''


def build_fixture() -> None:
    C.scratch_reset(C.FIXTURE)
    for path in (C.PROJ / "app", C.PROJ / "scripts", C.PROJ / "src", C.OTHER / "bin",
                 C.HOME):
        path.mkdir(parents=True, exist_ok=True)
    (C.PROJ / "app" / "__init__.py").write_text('"""Demo package for the launch matrix."""\n')
    (C.PROJ / "app" / "config.py").write_text('NAME = "demo"\n')
    (C.PROJ / "app" / "main.py").write_text(C.MAIN_SRC)
    (C.PROJ / "scripts" / "run.py").write_text(C.RUN_SRC)
    (C.PROJ / "scripts" / "run_fixed.py").write_text(C.RUN_FIXED_SRC)
    (C.PROJ / "scripts" / "run_uncaught.py").write_text(C.UNCAUGHT_SRC)
    (C.PROJ / "app" / "main_uncaught.py").write_text(C.UNCAUGHT_SRC)
    (C.PROJ / "src" / "srclib.py").write_text('MARKER = "src-layout"\n')
    link = C.OTHER / "bin" / "link.py"
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(C.PROJ / "scripts" / "run.py")
    if not (C.VENV / "bin" / "python").exists():
        subprocess_run([PY, "-m", "venv", str(C.VENV)])
    site = next((C.VENV / "lib").glob("python*/site-packages"))
    (site / "proj.pth").write_text(str(C.PROJ) + "\n")
    (site / "srclib.pth").write_text(str(C.PROJ / "src") + "\n")
    runapp = C.VENV / "bin" / "runapp"
    runapp.write_text(f"#!{C.VENV / 'bin' / 'python'}\n" + C.RUN_SRC)
    runapp.chmod(0o755)


def subprocess_run(argv: list[str]) -> None:
    import subprocess
    subprocess.run(argv, check=True, capture_output=True, text=True, timeout=180)


def cells() -> list[dict]:
    return [
        {"name": "script_app_main", "group": "script", "cwd": C.PROJ,
         "argv": [PY, "app/main.py"], "what": "python app/main.py from the project root"},
        {"name": "module_root", "group": "module", "cwd": C.PROJ,
         "argv": [PY, "-m", "app.main"], "what": "python -m app.main from the project root"},
        {"name": "module_other_cwd", "group": "module", "cwd": C.OTHER,
         "argv": [PY, "-m", "app.main"], "what": "python -m app.main from another directory"},
        {"name": "module_subdir_cwd", "group": "module", "cwd": C.PROJ / "scripts",
         "argv": [PY, "-m", "app.main"], "what": "python -m app.main from scripts/ inside the project"},
        {"name": "script_in_scripts", "group": "script", "cwd": C.PROJ,
         "argv": [PY, "scripts/run.py"], "what": "python scripts/run.py from the project root"},
        {"name": "script_pythonpath", "group": "script", "cwd": C.PROJ,
         "argv": [PY, "scripts/run.py"], "env": {"PYTHONPATH": str(C.PROJ)},
         "what": "python scripts/run.py with PYTHONPATH set to the project root"},
        {"name": "module_pythonpath_other", "group": "module", "cwd": C.OTHER,
         "argv": [PY, "-m", "app.main"], "env": {"PYTHONPATH": str(C.PROJ)},
         "what": "python -m app.main from elsewhere with PYTHONPATH set"},
        {"name": "safe_path_m", "group": "flag", "cwd": C.PROJ,
         "argv": [PY, "-P", "-m", "app.main"],
         "what": "python -P -m app.main: safe path, no cwd on sys.path"},
        {"name": "safe_path_env", "group": "flag", "cwd": C.PROJ,
         "argv": [PY, "-m", "app.main"], "env": {"PYTHONSAFEPATH": "1"},
         "what": "PYTHONSAFEPATH=1 python -m app.main"},
        {"name": "safe_path_with_pythonpath", "group": "flag", "cwd": C.PROJ,
         "argv": [PY, "-P", "-m", "app.main"], "env": {"PYTHONPATH": str(C.PROJ)},
         "what": "python -P -m app.main with PYTHONPATH: -P keeps PYTHONPATH"},
        {"name": "isolated_i", "group": "flag", "cwd": C.PROJ,
         "argv": [PY, "-I", "-c", CODE_APP], "env": {"PYTHONPATH": str(C.PROJ)},
         "what": "python -I -c 'import app' with PYTHONPATH and cwd set"},
        {"name": "dash_c_root", "group": "dash_c", "cwd": C.PROJ,
         "argv": [PY, "-c", CODE_APP], "what": "python -c 'import app' from the project root"},
        {"name": "dash_c_other", "group": "dash_c", "cwd": C.OTHER,
         "argv": [PY, "-c", CODE_APP], "what": "python -c 'import app' from another directory"},
        {"name": "stdin_script", "group": "stdin", "cwd": C.PROJ,
         "argv": [PY, "-"], "stdin": "run.py",
         "what": "python (stdin) < scripts/run.py from the project root"},
        {"name": "symlink_script", "group": "symlink", "cwd": C.OTHER,
         "argv": [PY, str(C.OTHER / "bin" / "link.py")],
         "what": "python bin/link.py, a symlink to scripts/run.py in another directory"},
        {"name": "cron_like", "group": "cron", "cwd": C.HOME,
         "argv": [PY, str(C.PROJ / "scripts" / "run.py")],
         "what": "cron shape: cwd=$HOME, no PYTHONPATH, absolute script path"},
        {"name": "venv_pth_script", "group": "venv", "cwd": C.OTHER,
         "argv": [str(C.VENV / "bin" / "python"), str(C.PROJ / "scripts" / "run.py")],
         "what": "venv python runs the script; proj.pth in venv site-packages adds the root"},
        {"name": "venv_console_script", "group": "venv", "cwd": C.OTHER,
         "argv": [str(C.VENV / "bin" / "runapp")],
         "what": "console script in venv/bin (shebang = venv python, proj.pth present)"},
        {"name": "quickfix_script", "group": "fix", "cwd": C.PROJ,
         "argv": [PY, "scripts/run_fixed.py"],
         "what": "scripts/run_fixed.py with the six-line quick fix at the top"},
        {"name": "no_site_m", "group": "flag", "cwd": C.PROJ,
         "argv": [PY, "-S", "-m", "app.main"],
         "what": "python -S -m app.main: no site module, cwd still on sys.path"},
        {"name": "src_pth_c", "group": "venv", "cwd": C.OTHER,
         "argv": [str(C.VENV / "bin" / "python"), "-c", CODE_SRC],
         "what": "venv python -c 'import srclib'; srclib.pth points at src/ (src layout)"},
        {"name": "uncaught_app_main", "group": "uncaught", "cwd": C.PROJ,
         "argv": [PY, "app/main_uncaught.py"],
         "what": "python app/main_uncaught.py with no try/except around import app"},
        {"name": "uncaught_in_scripts", "group": "uncaught", "cwd": C.PROJ,
         "argv": [PY, "scripts/run_uncaught.py"],
         "what": "python scripts/run_uncaught.py with no try/except around import app"},
    ]


def norm(text: str | None) -> str | None:
    if text is None:
        return None
    out = text.replace(str(C.FIXTURE), "<fixture>")
    out = out.replace(sys.executable, "<python>")
    out = out.replace("/usr/local/bin/python3", "<python>")
    return out


def arg_text(argv: list[str]) -> list[str]:
    out = []
    for arg in argv:
        if arg == PY or arg == str(C.VENV / "bin" / "python"):
            out.append("<python>")
        elif arg.startswith(str(C.FIXTURE)):
            out.append(arg.replace(str(C.FIXTURE), "<fixture>"))
        elif "sys_path0" in arg:
            out.append("<import app code>")
        else:
            out.append(arg)
    return out


def cwd_text(cwd: pathlib.Path) -> str:
    return str(cwd).replace(str(C.FIXTURE), "<fixture>")


def one(cell: dict) -> dict:
    runs = []
    for _ in range(RUNS):
        stdin_text = (C.PROJ / "scripts" / "run.py").read_text() if cell.get("stdin") else None
        done = C.run_command(cell["argv"], cell["cwd"], cell.get("env"), stdin_text)
        report = done["report"] or {}
        if not report:
            for line in done["stdout"].splitlines():
                if line.startswith("PATH0 "):
                    report = json.loads(line[len("PATH0 "):])
        sys_path0 = norm(report.get("sys_path0"))
        kinds = [C.classify(entry) for entry in (report.get("sys_path") or [])]
        runs.append({
            "rc": done["rc"],
            "ok": report.get("ok"),
            "error_type": report.get("error_type"),
            "error": norm(report.get("error")),
            "error_line": norm(done["error_line"]),
            "sys_path0": sys_path0,
            "sys_path0_kind": C.classify(report.get("sys_path0")),
            "sys_path_len": report.get("sys_path_len"),
            "package": report.get("package"),
            "module_file": norm(report.get("module_file")),
            "sys_path_kinds": kinds,
            "sys_path": [norm(entry) for entry in (report.get("sys_path") or [])],
        })
    keys = ("rc", "ok", "error_type", "error", "error_line", "sys_path0", "sys_path0_kind",
            "sys_path_len", "package", "module_file", "sys_path_kinds")
    signatures = {json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in runs}
    first = runs[0]
    return {
        "name": cell["name"], "group": cell["group"], "what": cell["what"],
        "argv": arg_text(cell["argv"]), "cwd": cwd_text(cell["cwd"]),
        "env": {k: norm(v) for k, v in (cell.get("env") or {}).items()},
        "stdin": cell.get("stdin"),
        "runs": RUNS, "identical_runs": RUNS if len(signatures) == 1 else 0,
        **{k: first[k] for k in keys},
        "sys_path": runs[0]["sys_path"],
    }


def main() -> None:
    names = sys.argv[1:]
    existing = {}
    if names and OUT.exists():
        data = json.loads(OUT.read_text(encoding="utf-8"))
        existing = data.get("cells", {})
    else:
        build_fixture()
    result = dict(existing)
    selected = cells()
    if names:
        selected = [cell for cell in selected if cell["name"] in names]
    for cell in selected:
        record = one(cell)
        result[cell["name"]] = record
        print(f"{cell['name']:28} rc={record['rc']} ok={record['ok']} "
              f"path0={record['sys_path0_kind']:22} identical={record['identical_runs']}/{RUNS} "
              f"{record['error'] or ''}")
    order = [cell["name"] for cell in cells() if cell["name"] in result]
    payload = {
        "meta": {"runs_each": RUNS, "cells": len(order), "runs_total": len(order) * RUNS,
                 "python": sys.version.split()[0], "fixture": "scratch/fixture/proj",
                 "report_prefix": C.REPORT_PREFIX},
        "cells": {name: result[name] for name in order},
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    ok_cells = sum(1 for name in order if result[name]["ok"])
    print(f"cells={len(order)} ok={ok_cells} fail={len(order) - ok_cells}")


if __name__ == "__main__":
    main()
