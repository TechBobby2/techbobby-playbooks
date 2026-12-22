"""Shared helpers for the article 86 probes: the fixture project and subprocess runner."""
from __future__ import annotations

import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRATCH = ROOT / "scratch"
FIXTURE = SCRATCH / "fixture"
PROJ = FIXTURE / "proj"
OTHER = FIXTURE / "other"
HOME = FIXTURE / "home"
VENV = FIXTURE / "venv"
VENV_B = FIXTURE / "venv_b"
VENV_A = FIXTURE / "venv_a"
PTH1 = FIXTURE / "pth_first"
PTH2 = FIXTURE / "pth_second"
VENDOR = FIXTURE / "vendor"
STDLIB = pathlib.Path("/usr/local/lib/python3.12")
STDLIB_ZIP = "/usr/local/lib/python312.zip"

REPORT_PREFIX = "REPORT "

MAIN_SRC = '''"""Entry point of the demo package."""
import json
import sys


def _report(ok, error=None, module_file=None):
    print("REPORT " + json.dumps({
        "sys_path0": sys.path[0] if sys.path else None,
        "sys_path": list(sys.path),
        "sys_path_len": len(sys.path),
        "package": __package__,
        "ok": ok,
        "error": error,
        "error_type": error.split(":")[0] if error else None,
        "module_file": module_file,
    }))


try:
    from app import config
except Exception as exc:  # noqa: BLE001 - the probe records the message
    _report(False, f"{type(exc).__name__}: {exc}")
else:
    _report(True, None, config.__file__)
'''

RUN_SRC = '''"""A script in scripts/ that imports the package from the project root."""
import json
import sys


def _report(ok, error=None, module_file=None):
    print("REPORT " + json.dumps({
        "sys_path0": sys.path[0] if sys.path else None,
        "sys_path": list(sys.path),
        "sys_path_len": len(sys.path),
        "package": __package__,
        "ok": ok,
        "error": error,
        "error_type": error.split(":")[0] if error else None,
        "module_file": module_file,
    }))


try:
    import app
    from app import config
except Exception as exc:  # noqa: BLE001
    _report(False, f"{type(exc).__name__}: {exc}")
else:
    _report(True, None, config.__file__)
'''

RUN_FIXED_SRC = '''"""The same script with the quick fix from the article at the top."""
from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    root = Path(__file__).resolve().parents[1]
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

import json


def _report(ok, error=None, module_file=None):
    print("REPORT " + json.dumps({
        "sys_path0": sys.path[0] if sys.path else None,
        "sys_path": list(sys.path),
        "sys_path_len": len(sys.path),
        "package": __package__,
        "ok": ok,
        "error": error,
        "error_type": error.split(":")[0] if error else None,
        "module_file": module_file,
    }))


try:
    import app
    from app import config
except Exception as exc:  # noqa: BLE001
    _report(False, f"{type(exc).__name__}: {exc}")
else:
    _report(True, None, config.__file__)
'''


def classify(entry: str | None) -> str:
    """Name a sys.path entry by the role it plays in the fixture."""
    if entry is None:
        return "none"
    if entry == "":
        return "cwd (empty string)"
    path = pathlib.Path(entry)
    table = {
        PROJ: "project root",
        PROJ / "app": "app/ (script dir)",
        PROJ / "scripts": "scripts/ (script dir)",
        OTHER: "other/ cwd",
        HOME: "home/ cwd",
        VENV / "bin": "venv/bin (script dir)",
        VENDOR: "vendor/ (PYTHONPATH)",
        PTH1: "pth_first/",
        PTH2: "pth_second/",
        PROJ / "src": "src/ (from .pth)",
    }
    if path in table:
        return table[path]
    if entry == STDLIB_ZIP:
        return "python312.zip"
    if path == STDLIB:
        return "stdlib"
    if path == STDLIB / "lib-dynload":
        return "lib-dynload"
    if "site-packages" in entry:
        return "site-packages"
    return entry


def run_command(argv: list[str], cwd: pathlib.Path, env: dict | None = None,
                stdin_text: str | None = None, timeout: float = 60) -> dict:
    base = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(HOME),
            "LANG": "C.UTF-8"}
    if env:
        base.update(env)
    done = subprocess.run(argv, cwd=str(cwd), env=base, input=stdin_text,
                          capture_output=True, text=True, timeout=timeout)
    report = None
    for line in done.stdout.splitlines():
        if line.startswith(REPORT_PREFIX):
            report = json.loads(line[len(REPORT_PREFIX):])
    stderr_lines = [line.strip() for line in done.stderr.splitlines() if line.strip()]
    error_line = stderr_lines[-1] if stderr_lines else None
    return {"rc": done.returncode, "report": report, "stdout": done.stdout,
            "stderr": done.stderr, "error_line": error_line}


def pyc_header(path: pathlib.Path) -> dict:
    data = path.read_bytes()
    flags = int.from_bytes(data[4:8], "little")
    mode = {0: "timestamp", 1: "unchecked-hash", 3: "checked-hash"}.get(flags, str(flags))
    return {"magic": data[:4].hex(), "flags": flags, "mode": mode,
            "header_hex": data[:16].hex()}


def scratch_reset(path: pathlib.Path) -> None:
    import shutil
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    if sys.version_info < (3, 12):
        raise SystemExit("this harness is written for CPython 3.12")


UNCAUGHT_SRC = '''"""The same script left uncaught, so the process exits the way a user sees it."""
import json
import sys

print("PATH0 " + json.dumps({"sys_path0": sys.path[0] if sys.path else None,
                             "sys_path": list(sys.path), "package": __package__}))
import app  # noqa: E402,F401  - fails when the project root is not on sys.path
'''
