#!/usr/bin/env python3
"""Record the host, interpreter and asyncio policy for article 105."""
from __future__ import annotations

import asyncio
import glob
import json
import os
import pathlib
import platform
import resource
import selectors
import sys
import tempfile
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
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    tmpdir = tempfile.gettempdir()
    fstype = None
    for line in open("/proc/mounts", encoding="utf-8"):
        parts = line.split()
        if parts[1] == tmpdir:
            fstype = parts[2]
    policy = asyncio.get_event_loop_policy()
    loop = asyncio.new_event_loop()
    record = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_compiler": platform.python_compiler(),
        "python_build": " ".join(platform.python_build()),
        "libc": " ".join(platform.libc_ver()),
        "cpus": os.cpu_count(),
        "mem": meminfo(),
        "default_selector": selectors.DefaultSelector.__name__,
        "rlimit_nofile_soft": soft,
        "rlimit_nofile_hard": hard,
        "tmpdir": tmpdir,
        "tmp_fstype": fstype,
        "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "switch_interval": sys.getswitchinterval(),
        "threads_at_start": 1,
        "policy": type(policy).__name__,
        "policy_module": type(policy).__module__,
        "event_loop_class": type(loop).__name__,
        "event_loop_module": type(loop).__module__,
        "get_event_loop_type": type(asyncio.get_event_loop).__name__,
        "get_event_loop_module": asyncio.get_event_loop.__module__,
        "warnings_filters": len(list(__import__("warnings").filters)),
        "python_binaries": ", ".join(sorted(pathlib.Path(path).name for path in
                                             glob.glob("/usr/local/bin/python3*")
                                             + glob.glob("/usr/bin/python3*")
                                             if not path.endswith("-config"))),
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    loop.close()
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "machine", "python", "python_compiler", "libc", "cpus",
                       "default_selector", "rlimit_nofile_soft", "rlimit_nofile_hard",
                       "policy", "event_loop_class")}, indent=1))


if __name__ == "__main__":
    main()
