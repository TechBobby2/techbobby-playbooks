#!/usr/bin/env python3
"""Record the host and the interpreter the import matrix ran on."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import resource
import sys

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
        "rlimits": {},
    }
    for name in ("RLIMIT_NOFILE", "RLIMIT_NPROC", "RLIMIT_AS"):
        soft, hard = resource.getrlimit(getattr(resource, name))
        record["rlimits"][name] = {"soft": soft, "hard": hard}
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "python", "python_compiler", "libc", "cpus")}, indent=1))


if __name__ == "__main__":
    main()
