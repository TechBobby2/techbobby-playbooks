"""`.pth` import lines executed by the site module, measured on isolated venvs.

    python3 probes/04_pth_import.py     # 6 cells x 7 runs -> results/04_pth_import.json

site.addpackage reads each .pth file in sorted filename order; a line starting with
"import " or "import\t" is exec()'d in addpackage's own frame (where sitedir is bound),
anything else is a path line appended after site-packages. An exception is printed to
stderr, the remainder of that file is skipped, and the loop continues with the next file.
Each cell below runs one venv interpreter and reads a REPORT line the child prints.
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "04_pth_import.json"
RUNS = 7
PY = sys.executable
WORK = C.SCRATCH / "pthimp"
EMPTY = WORK / "empty"
IMPA = WORK / "imp_a"
IMPB = WORK / "imp_b"
IMPC = WORK / "imp_c"

CODE = '''import sys, json
try:
    import conf
except Exception as exc:
    origin, module_file, error = None, None, f"{type(exc).__name__}: {exc}"
else:
    origin, module_file, error = conf.ORIGIN, conf.__file__, None
extra = {"hook_a": "pthhook_a" in sys.modules, "hook_c": "pthhook_c" in sys.modules,
         "hook_partial": "pthhook_partial" in sys.modules}
print("REPORT\\t" + json.dumps({"ok": error is None, "origin": origin,
      "module_file": module_file, "error": error, "sys_path": list(sys.path),
      "sys_path_len": len(sys.path), "package": __package__, "extra": extra}))
'''


def make_venv(path: pathlib.Path) -> pathlib.Path:
    if (path / "bin" / "python").exists():
        import shutil
        shutil.rmtree(path)
    subprocess.run([PY, "-m", "venv", str(path)], check=True, capture_output=True)
    return next((path / "lib").glob("python*/site-packages"))


def hook(site: pathlib.Path, name: str, target: pathlib.Path) -> None:
    (site / f"{name}.py").write_text(
        "import sys\n"
        f"sys.path.append({str(target)!r})\n"
        "RAN = True\n", encoding="utf-8")


def build() -> dict:
    import shutil
    if WORK.exists():
        shutil.rmtree(WORK)
    for path in (EMPTY, IMPA, IMPB, IMPC):
        path.mkdir(parents=True, exist_ok=True)
    (IMPA / "conf.py").write_text('ORIGIN = "pth import a"\n', encoding="utf-8")
    (IMPB / "conf.py").write_text('ORIGIN = "pth path b"\n', encoding="utf-8")
    (IMPC / "conf.py").write_text('ORIGIN = "pth import c"\n', encoding="utf-8")

    # venv_order: a_import.pth (import -> IMPA), b_path.pth (path -> IMPB),
    # c_import.pth (import -> IMPC); files are processed in sorted filename order.
    site = make_venv(WORK / "venv_order")
    hook(site, "pthhook_a", IMPA)
    hook(site, "pthhook_c", IMPC)
    (site / "a_import.pth").write_text("import pthhook_a\n", encoding="utf-8")
    (site / "b_path.pth").write_text(f"{IMPB}\n", encoding="utf-8")
    (site / "c_import.pth").write_text("import pthhook_c\n", encoding="utf-8")

    site = make_venv(WORK / "venv_tab")
    hook(site, "pthhook_a", IMPA)
    (site / "a_tab.pth").write_text("import\tpthhook_a\n", encoding="utf-8")

    site = make_venv(WORK / "venv_site")
    extra = site / "extra"
    extra.mkdir(parents=True, exist_ok=True)
    (extra / "conf.py").write_text('ORIGIN = "pth import sitedir"\n', encoding="utf-8")
    (site / "a_site.pth").write_text(
        'import os, sys; sys.path.append(os.path.join(sitedir, "extra"))\n',
        encoding="utf-8")

    site = make_venv(WORK / "venv_err")
    hook(site, "pthhook_partial", IMPA)
    (site / "a_bad.pth").write_text(
        "import pthhook_partial, no_such_pth_module\n" + f"{IMPB}\n", encoding="utf-8")
    (site / "b_after.pth").write_text(f"{IMPC}\n", encoding="utf-8")
    return {"order": WORK / "venv_order" / "bin" / "python",
            "tab": WORK / "venv_tab" / "bin" / "python",
            "site": WORK / "venv_site" / "bin" / "python",
            "err": WORK / "venv_err" / "bin" / "python"}


def cells(py: dict) -> list[dict]:
    return [
        {"name": "import_line_ordering", "python": py["order"],
         "argv": ["-c", CODE],
         "what": "a_import.pth (import -> imp_a), b_path.pth (path -> imp_b), "
                 "c_import.pth (import -> imp_c) in sorted filename order"},
        {"name": "import_line_before_user_code", "python": py["order"],
         "argv": ["-c", CODE],
         "what": "the import line has already run when the first line of -c code runs"},
        {"name": "import_line_tab_separator", "python": py["tab"],
         "argv": ["-c", CODE],
         "what": "a line beginning with 'import' followed by a tab is executed too"},
        {"name": "import_line_sees_sitedir", "python": py["site"],
         "argv": ["-c", CODE],
         "what": "the line is exec()'d in addpackage's frame, where sitedir is bound"},
        {"name": "import_line_error_swallowed", "python": py["err"],
         "argv": ["-c", CODE],
         "what": "a failing import line: error printed, rest of that file ignored, "
                 "next .pth file still processed, process exits 0"},
        {"name": "import_line_skipped_with_S", "python": py["order"],
         "argv": ["-S", "-c", CODE],
         "what": "python -S skips site, so neither import lines nor path lines run"},
    ]


def classify(entry: str | None) -> str:
    if entry is None:
        return "none"
    if entry == "":
        return "cwd (empty string)"
    path = pathlib.Path(entry)
    table = {
        IMPA: "imp_a/ (from import line)",
        IMPB: "imp_b/ (from path line)",
        IMPC: "imp_c/ (from import line)",
    }
    if path in table:
        return table[path]
    if entry.endswith("/site-packages/extra"):
        return "extra/ (under site-packages)"
    if "site-packages" in entry:
        return "site-packages"
    if "venv_order" in entry or "venv_tab" in entry or "venv_site" in entry \
            or "venv_err" in entry:
        return entry.replace(str(WORK) + "/", "")
    if entry.endswith("python312.zip"):
        return "python312.zip"
    if entry.endswith("/python3.12"):
        return "stdlib"
    if entry.endswith("/lib-dynload"):
        return "lib-dynload"
    return entry.replace(str(WORK) + "/", "<work>/")


def norm(text: str | None) -> str | None:
    if text is None:
        return None
    out = text.replace(str(WORK), "<work>")
    out = out.replace(sys.executable, "<python>")
    return out


def arg_text(argv: list[str]) -> list[str]:
    out = []
    for arg in argv:
        if arg == CODE:
            out.append("<report code>")
        elif arg.startswith(str(WORK)):
            out.append(arg.replace(str(WORK), "<work>"))
        else:
            out.append(arg)
    return out


def one(cell: dict) -> dict:
    runs = []
    for _ in range(RUNS):
        done = C.run_command([cell["python"], *cell["argv"]], EMPTY)
        report = {}
        for line in done["stdout"].splitlines():
            if line.startswith("REPORT\t"):
                report = json.loads(line.split("\t", 1)[1])
        stderr_lines = [line for line in done["stderr"].splitlines() if line.strip()]
        runs.append({
            "rc": done["rc"],
            "ok": report.get("ok"),
            "origin": report.get("origin"),
            "module_file": norm(report.get("module_file")),
            "error": norm(report.get("error")),
            "sys_path": [norm(entry) for entry in report.get("sys_path", [])],
            "sys_path_kinds": [classify(entry) for entry in report.get("sys_path", [])],
            "sys_path_len": report.get("sys_path_len"),
            "package": report.get("package"),
            "extra": report.get("extra"),
            "stderr_head": norm(stderr_lines[0]) if stderr_lines else None,
            "stderr_last": norm(stderr_lines[-1]) if stderr_lines else None,
            "stderr_count": len(stderr_lines),
        })
    keys = ("rc", "ok", "origin", "module_file", "error", "sys_path_kinds", "sys_path_len",
            "package", "extra", "stderr_head", "stderr_last", "stderr_count")
    signatures = {json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in runs}
    first = runs[0]
    return {"name": cell["name"], "what": cell["what"],
            "argv": ["<python>", *arg_text(cell["argv"])], "cwd": "<work>/empty",
            "runs": RUNS, "identical_runs": RUNS if len(signatures) == 1 else 0,
            **{k: first[k] for k in keys},
            "sys_path": first["sys_path"]}


def main() -> None:
    py = build()
    records = {}
    for cell in cells(py):
        record = one(cell)
        records[cell["name"]] = record
        print(f"{cell['name']:30} rc={record['rc']} ok={record['ok']} "
              f"origin={str(record['origin']):22} identical={record['identical_runs']}/{RUNS} "
              f"{record['error'] or ''}")
        if record["stderr_head"]:
            print(f"    stderr: {record['stderr_head']} ... {record['stderr_last']}")
    payload = {
        "meta": {"runs_each": RUNS, "cells": len(records), "runs_total": len(records) * RUNS,
                 "python": sys.version.split()[0],
                 "order": "site.addpackage: .pth files in sorted filename order, lines in "
                          "file order; 'import ' or 'import\\t' lines exec() in addpackage's "
                          "frame; exceptions printed and the rest of that file skipped"},
        "cells": records,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"cells={len(records)}")


if __name__ == "__main__":
    main()
