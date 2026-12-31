#!/usr/bin/env python3
"""Record the host, interpreter, OpenSSL library and runtime settings for article 104."""
from __future__ import annotations

import glob
import json
import os
import pathlib
import platform
import resource
import select
import selectors
import shutil
import ssl
import subprocess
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


def openssl_cli() -> str:
    exe = shutil.which("openssl")
    if not exe:
        return "not found"
    return subprocess.run([exe, "version"], capture_output=True, text=True).stdout.strip()


def main() -> None:
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    tmpdir = tempfile.gettempdir()
    fstype = None
    for line in open("/proc/mounts", encoding="utf-8"):
        parts = line.split()
        if parts[1] == tmpdir:
            fstype = parts[2]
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
        "openssl": ssl.OPENSSL_VERSION,
        "openssl_info": list(ssl.OPENSSL_VERSION_INFO),
        "openssl_cli": openssl_cli(),
        "has_tls13": ssl.HAS_TLSv1_3,
        "default_verify": "CERT_REQUIRED" if ssl.create_default_context().verify_mode == ssl.CERT_REQUIRED else "other",
        "select_epoll": hasattr(select, "epoll"),
        "select_poll": hasattr(select, "poll"),
        "select_kqueue": hasattr(select, "kqueue"),
        "select_devpoll": hasattr(select, "devpoll"),
        "default_selector": selectors.DefaultSelector.__name__,
        "rlimit_nofile_soft": soft,
        "rlimit_nofile_hard": hard,
        "tmpdir": tmpdir,
        "tmp_fstype": fstype,
        "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "switch_interval": sys.getswitchinterval(),
        "python_binaries": ", ".join(sorted(pathlib.Path(path).name for path in
                                             glob.glob("/usr/local/bin/python3*")
                                             + glob.glob("/usr/bin/python3*")
                                             if not path.endswith("-config"))),
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "machine", "python", "python_compiler", "libc", "cpus",
                       "openssl", "openssl_cli", "has_tls13", "default_selector",
                       "rlimit_nofile_soft", "rlimit_nofile_hard", "tmp_fstype")}, indent=1))


if __name__ == "__main__":
    main()
