"""Precedence: when two copies of a module exist, which one wins in each launch shape.

    python3 probes/03_precedence.py     # 11 cells x 7 runs -> results/03_precedence.json
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "03_precedence.json"
RUNS = 7
PY = sys.executable
EMPTY = C.FIXTURE / "empty"

TAB = "\x1f"

SHOWCONF = '''"""Print which copy of conf this process imported (no json: json may be shadowed)."""
import sys
try:
    import conf
except Exception as exc:
    print("REPORT\\t\\t\\t" + f"{type(exc).__name__}: {exc}" + "\\t" + "\x1f".join(sys.path))
else:
    print("REPORT\\t" + conf.ORIGIN + "\\t" + conf.__file__ + "\\t\\t" + "\x1f".join(sys.path))
'''

SHOWJSON = '''"""Print whether import json loaded the local json.py or the standard library."""
import json
import sys
print("REPORT\\t" + getattr(json, "ORIGIN", "stdlib") + "\\t" + json.__file__ + "\\t\\t" + "\x1f".join(sys.path))
'''

CODE_CONF = '''import sys
try:
    import conf
except Exception as exc:
    print("REPORT\\t\\t\\t" + f"{type(exc).__name__}: {exc}" + "\\t" + "\x1f".join(sys.path))
else:
    print("REPORT\\t" + conf.ORIGIN + "\\t" + conf.__file__ + "\\t\\t" + "\x1f".join(sys.path))
'''

CODE_JSON = '''import json, sys
print("REPORT\\t" + getattr(json, "ORIGIN", "stdlib") + "\\t" + json.__file__ + "\\t\\t" + "\x1f".join(sys.path))
'''


def make_venv(path: pathlib.Path, pths: list[tuple[str, pathlib.Path]], site_conf: bool) -> pathlib.Path:
    if not (path / "bin" / "python").exists():
        subprocess.run([PY, "-m", "venv", str(path)], check=True, capture_output=True)
    site = next((path / "lib").glob("python*/site-packages"))
    for name, target in pths:
        (site / name).write_text(str(target) + "\n")
    if site_conf:
        (site / "conf.py").write_text('ORIGIN = "site-packages"\n')
    return path / "bin" / "python"


def build_fixture() -> None:
    C.scratch_reset(C.FIXTURE)
    for path in (C.PROJ / "scripts", C.VENDOR, C.PTH1, C.PTH2, C.OTHER, EMPTY):
        path.mkdir(parents=True, exist_ok=True)
    (C.PROJ / "conf.py").write_text('ORIGIN = "project root"\n')
    (C.PROJ / "scripts" / "conf.py").write_text('ORIGIN = "scripts dir"\n')
    (C.PROJ / "scripts" / "json.py").write_text('ORIGIN = "scripts dir json"\n')
    (C.PROJ / "scripts" / "showconf.py").write_text(SHOWCONF)
    (C.PROJ / "scripts" / "showjson.py").write_text(SHOWJSON)
    (C.OTHER / "conf.py").write_text('ORIGIN = "cwd"\n')
    (C.OTHER / "showconf.py").write_text(SHOWCONF)
    (C.VENDOR / "conf.py").write_text('ORIGIN = "PYTHONPATH"\n')
    (C.VENDOR / "json.py").write_text('ORIGIN = "PYTHONPATH json"\n')
    (C.PTH1 / "conf.py").write_text('ORIGIN = "pth first"\n')
    (C.PTH2 / "conf.py").write_text('ORIGIN = "pth second"\n')
    make_venv(C.VENV_A, [("a_first.pth", C.PTH1), ("b_second.pth", C.PTH2)], True)
    make_venv(C.VENV_B, [("a_first.pth", C.PTH1), ("b_second.pth", C.PTH2)], False)


def cells() -> list[dict]:
    va = str(C.VENV_A / "bin" / "python")
    vb = str(C.VENV_B / "bin" / "python")
    return [
        {"name": "script_dir_beats_all", "cwd": EMPTY,
         "argv": [va, str(C.PROJ / "scripts" / "showconf.py")],
         "env": {"PYTHONPATH": str(C.VENDOR)}, "module": "conf",
         "what": "script dir vs PYTHONPATH vs site-packages (venv_a)"},
        {"name": "pythonpath_beats_site", "cwd": EMPTY,
         "argv": [va, "-c", CODE_CONF], "env": {"PYTHONPATH": str(C.VENDOR)},
         "module": "conf", "what": "PYTHONPATH vs site-packages (venv_a has conf.py)"},
        {"name": "cwd_beats_site", "cwd": C.OTHER,
         "argv": [va, "-c", CODE_CONF], "module": "conf",
         "what": "python -c cwd (empty-string sys.path[0]) vs site-packages"},
        {"name": "cwd_beats_pythonpath", "cwd": C.OTHER,
         "argv": [va, "-m", "showconf"], "env": {"PYTHONPATH": str(C.VENDOR)},
         "module": "conf", "what": "python -m: cwd before PYTHONPATH"},
        {"name": "isolated_uses_site", "cwd": C.OTHER,
         "argv": [va, "-I", "-c", CODE_CONF], "env": {"PYTHONPATH": str(C.VENDOR)},
         "module": "conf", "what": "python -I: ignores cwd and PYTHONPATH, venv site wins"},
        {"name": "site_beats_pth", "cwd": EMPTY,
         "argv": [va, "-c", CODE_CONF], "module": "conf",
         "what": "site-packages/conf.py vs a_first.pth/b_second.pth targets"},
        {"name": "pth_alphabetical_first", "cwd": EMPTY,
         "argv": [vb, "-c", CODE_CONF], "module": "conf",
         "what": "venv_b (no site conf): a_first.pth before b_second.pth"},
        {"name": "pth_skipped_with_S", "cwd": EMPTY,
         "argv": [vb, "-S", "-c", CODE_CONF], "module": "conf",
         "what": "venv_b -S: no site module, so no .pth path is added"},
        {"name": "stdlib_shadow_script_dir", "cwd": EMPTY,
         "argv": [PY, str(C.PROJ / "scripts" / "showjson.py")], "module": "json",
         "what": "scripts/json.py beside the script vs the standard library json"},
        {"name": "stdlib_shadow_pythonpath", "cwd": EMPTY,
         "argv": [PY, "-c", CODE_JSON], "env": {"PYTHONPATH": str(C.VENDOR)},
         "module": "json", "what": "PYTHONPATH json.py vs the standard library json"},
        {"name": "stdlib_wins_isolated", "cwd": EMPTY,
         "argv": [PY, "-I", str(C.PROJ / "scripts" / "showjson.py")], "module": "json",
         "what": "python -I: script dir is not on sys.path, so stdlib json wins"},
    ]


def norm(text: str | None) -> str | None:
    if text is None:
        return None
    out = text.replace(str(C.FIXTURE), "<fixture>")
    out = out.replace(sys.executable, "<python>")
    return out


def arg_text(argv: list[str]) -> list[str]:
    out = []
    for arg in argv:
        if arg == PY or arg == str(C.VENV_A / "bin" / "python") or arg == str(C.VENV_B / "bin" / "python"):
            out.append("<python>" if arg == PY else arg.replace(str(C.FIXTURE), "<fixture>"))
        elif arg.startswith(str(C.FIXTURE)):
            out.append(arg.replace(str(C.FIXTURE), "<fixture>"))
        elif "REPORT" in arg:
            out.append("<import and report code>")
        else:
            out.append(arg)
    return out


def main() -> None:
    build_fixture()
    records = {}
    for cell in cells():
        runs = []
        for _ in range(RUNS):
            done = C.run_command(cell["argv"], cell["cwd"], cell.get("env"))
            report = {}
            for line in done["stdout"].splitlines():
                if line.startswith("REPORT\t"):
                    parts = line.split("\t")
                    origin = parts[1] if len(parts) > 1 and parts[1] else None
                    module_file = parts[2] if len(parts) > 2 and parts[2] else None
                    error = parts[3] if len(parts) > 3 and parts[3] else None
                    entries = parts[4].split("\x1f") if len(parts) > 4 and parts[4] else []
                    report = {"origin": origin, "module_file": module_file, "error": error,
                              "ok": origin is not None, "sys_path": entries}
            runs.append({
                "rc": done["rc"],
                "ok": report.get("ok"),
                "origin": report.get("origin"),
                "module_file": norm(report.get("module_file")),
                "error": norm(report.get("error") or done["error_line"]),
                "sys_path_kinds": [C.classify(entry) for entry in report.get("sys_path", [])],
                "sys_path": [norm(entry) for entry in report.get("sys_path", [])],
            })
        keys = ("ok", "origin", "module_file", "error", "sys_path_kinds")
        signatures = {json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in runs}
        first = runs[0]
        record = {"name": cell["name"], "module": cell["module"], "what": cell["what"],
                  "argv": arg_text(cell["argv"]),
                  "cwd": str(cell["cwd"]).replace(str(C.FIXTURE), "<fixture>"),
                  "env": {k: norm(v) for k, v in (cell.get("env") or {}).items()},
                  "runs": RUNS, "identical_runs": RUNS if len(signatures) == 1 else 0,
                  **{k: first[k] for k in keys},
                  "sys_path": first["sys_path"]}
        records[cell["name"]] = record
        print(f"{cell['name']:26} origin={str(record['origin']):14} "
              f"identical={record['identical_runs']}/{RUNS} {record['error'] or ''}")
    payload = {"meta": {"runs_each": RUNS, "cells": len(records), "runs_total": len(records) * RUNS,
                        "python": sys.version.split()[0]},
               "cells": records}
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
