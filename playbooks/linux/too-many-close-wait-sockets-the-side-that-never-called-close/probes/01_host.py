"""Record the host facts the article quotes: kernel, Python, sysctls, ss, cell counts.

    python3 probes/01_host.py     # writes results/01_host.json
"""
from __future__ import annotations

import ctypes
import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "01_host.json"
sys.path.insert(0, str(HERE))

import cells  # noqa: E402


def sysctl(path: str) -> str | None:
    try:
        return pathlib.Path(f"/proc/sys/{path}").read_text().strip()
    except OSError:
        return None


def main() -> None:
    uname = os.uname()
    libc = ctypes.CDLL(None)
    libc.gnu_get_libc_version.restype = ctypes.c_char_p
    glibc = libc.gnu_get_libc_version().decode()
    ss = subprocess.run(["ss", "-tan"], capture_output=True, text=True)
    record = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "kernel": uname.release,
        "machine": uname.machine,
        "libc": glibc,
        "cpus": os.cpu_count(),
        "platform": f"{uname.sysname} {uname.release} {uname.machine}",
        "sysctl": {
            "tcp_fin_timeout": sysctl("net/ipv4/tcp_fin_timeout"),
            "tcp_tw_reuse": sysctl("net/ipv4/tcp_tw_reuse"),
            "tcp_max_orphans": sysctl("net/ipv4/tcp_max_orphans"),
            "tcp_max_tw_buckets": sysctl("net/ipv4/tcp_max_tw_buckets"),
            "somaxconn": sysctl("net/core/somaxconn"),
        },
        "ss_rc": ss.returncode,
        "ss_stderr": ss.stderr.strip(),
        "ss_rows": max(0, len(ss.stdout.strip().splitlines()) - 1),
        "cells": len(cells.CELLS),
        "groups": cells.grouping(),
        "loopback": "127.0.0.1",
    }
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
