#!/usr/bin/env python3
"""Record the host and the interpreter the dict-iteration experiments ran on."""
from __future__ import annotations

import glob
import json
import os
import pathlib
import platform
import shutil
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"


def meminfo() -> dict:
    out = {}
    for line in open("/proc/meminfo", encoding="utf-8"):
        key, rest = line.split(":", 1)
        parts = rest.split()
        if key in ("MemTotal", "SwapTotal"):
            out[key] = int(parts[0]) // 1024
    return out


def main() -> None:
    record = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_compiler": platform.python_compiler(),
        "python_build": " ".join(platform.python_build()),
        "libc": " ".join(platform.libc_ver()),
        "cpus": os.cpu_count(),
        "uid": os.getuid(),
        "euid": os.geteuid(),
        "mem": meminfo(),
        "filesystem_encoding": sys.getfilesystemencoding(),
        "dont_write_bytecode": bool(sys.dont_write_bytecode),
        "executable": sys.executable,
        "platform": platform.platform(),
        "default_tz": os.environ.get("TZ", "(unset)"),
        "tzname": list(time.tzname),
        "switch_interval": sys.getswitchinterval(),
        "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "sqlite": __import__("sqlite3").sqlite_version,
        "python313_installed": shutil.which("python3.13") is not None,
        "python313_path": shutil.which("python3.13") or "not found",
        "python_binaries": ", ".join(sorted(pathlib.Path(path).name for path in
                                             glob.glob("/usr/local/bin/python3*")
                                             + glob.glob("/usr/bin/python3*")
                                             if not path.endswith("-config"))),
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "python", "python_compiler", "libc", "cpus", "sqlite",
                       "switch_interval", "gil_enabled", "python313_installed")}, indent=1))


if __name__ == "__main__":
    main()
