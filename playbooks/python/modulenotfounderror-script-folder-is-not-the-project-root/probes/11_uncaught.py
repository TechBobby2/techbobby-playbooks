"""The failure cells left uncaught: exit code and last stderr line, 7 runs each.

    python3 probes/11_uncaught.py     # 10 cells x 7 runs -> results/11_uncaught.json

The launch matrix catches the exception so a REPORT line can be printed. These cells run
the same failing launches with nothing caught, so the process ends the way an operator's
shell sees it: the exit code and the last line on stderr.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "11_uncaught.json"
RUNS = 7
PY = sys.executable


def launch_module():
    spec = importlib.util.spec_from_file_location("launch_probe_02", HERE / "02_launch.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def build_fixture() -> None:
    launch_module().build_fixture()
    link = C.OTHER / "bin" / "link_uncaught.py"
    if link.exists() or link.is_symlink():
        link.unlink()
    link.symlink_to(C.PROJ / "scripts" / "run_uncaught.py")


def cells() -> list[dict]:
    return [
        {"name": "uncaught_script_app_main",
         "what": "python app/main_uncaught.py from the project root",
         "cwd": C.PROJ, "argv": [PY, "app/main_uncaught.py"]},
        {"name": "uncaught_script_in_scripts",
         "what": "python scripts/run_uncaught.py from the project root",
         "cwd": C.PROJ, "argv": [PY, "scripts/run_uncaught.py"]},
        {"name": "uncaught_cron_like",
         "what": "cron shape: cwd=$HOME, no PYTHONPATH, absolute script path",
         "cwd": C.HOME, "argv": [PY, str(C.PROJ / "scripts" / "run_uncaught.py")]},
        {"name": "uncaught_symlink_script",
         "what": "python bin/link_uncaught.py, a symlink to scripts/run_uncaught.py",
         "cwd": C.OTHER, "argv": [PY, str(C.OTHER / "bin" / "link_uncaught.py")]},
        {"name": "uncaught_dash_c_other",
         "what": "python -c 'import app' from another directory",
         "cwd": C.OTHER, "argv": [PY, "-c", "import app"]},
        {"name": "uncaught_isolated_i",
         "what": "python -I -c 'import app' with PYTHONPATH and cwd set",
         "cwd": C.PROJ, "argv": [PY, "-I", "-c", "import app"],
         "env": {"PYTHONPATH": str(C.PROJ)}},
        {"name": "uncaught_module_other_cwd",
         "what": "python -m app.main from another directory",
         "cwd": C.OTHER, "argv": [PY, "-m", "app.main"]},
        {"name": "uncaught_module_subdir_cwd",
         "what": "python -m app.main from scripts/ inside the project",
         "cwd": C.PROJ / "scripts", "argv": [PY, "-m", "app.main"]},
        {"name": "uncaught_safe_path_m",
         "what": "python -P -m app.main from the project root",
         "cwd": C.PROJ, "argv": [PY, "-P", "-m", "app.main"]},
        {"name": "uncaught_safe_path_env",
         "what": "PYTHONSAFEPATH=1 python -m app.main from the project root",
         "cwd": C.PROJ, "argv": [PY, "-m", "app.main"],
         "env": {"PYTHONSAFEPATH": "1"}},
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
        if arg == PY:
            out.append("<python>")
        elif arg.startswith(str(C.FIXTURE)):
            out.append(arg.replace(str(C.FIXTURE), "<fixture>"))
        else:
            out.append(arg)
    return out


def one(cell: dict) -> dict:
    runs = []
    for _ in range(RUNS):
        done = C.run_command(cell["argv"], cell["cwd"], cell.get("env"))
        stderr_lines = [line.rstrip() for line in done["stderr"].splitlines() if line.strip()]
        stdout_lines = [line for line in done["stdout"].splitlines() if line.startswith("PATH0 ")]
        runs.append({
            "rc": done["rc"],
            "stderr_last": norm(stderr_lines[-1]) if stderr_lines else None,
            "stderr_count": len(stderr_lines),
            "has_traceback": any(line.startswith("Traceback (most recent call last):")
                                 for line in stderr_lines),
            "error_type": (stderr_lines[-1].split(":", 1)[0]
                           if stderr_lines else None),
            "module_not_found": any("ModuleNotFoundError: No module named 'app'" in line
                                    for line in stderr_lines),
            "path0_printed": bool(stdout_lines),
        })
    keys = ("rc", "stderr_last", "stderr_count", "has_traceback", "error_type",
            "module_not_found", "path0_printed")
    signatures = {json.dumps({k: r[k] for k in keys}, sort_keys=True) for r in runs}
    first = runs[0]
    return {"name": cell["name"], "what": cell["what"],
            "argv": arg_text(cell["argv"]),
            "cwd": str(cell["cwd"]).replace(str(C.FIXTURE), "<fixture>"),
            "env": {k: norm(v) for k, v in (cell.get("env") or {}).items()},
            "runs": RUNS, "identical_runs": RUNS if len(signatures) == 1 else 0,
            **{k: first[k] for k in keys}}


def main() -> None:
    build_fixture()
    records = {}
    for cell in cells():
        record = one(cell)
        records[cell["name"]] = record
        print(f"{cell['name']:30} rc={record['rc']} identical={record['identical_runs']}/{RUNS} "
              f"tb={record['has_traceback']} last={record['stderr_last']}")
    payload = {
        "meta": {"runs_each": RUNS, "cells": len(records), "runs_total": len(records) * RUNS,
                 "python": sys.version.split()[0],
                 "note": "nothing caught: the process exits the way the shell sees it"},
        "cells": records,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    exits = sorted({record["rc"] for record in records.values()})
    print(f"cells={len(records)} exit codes={exits}")


if __name__ == "__main__":
    main()
