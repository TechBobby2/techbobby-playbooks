#!/usr/bin/env python3
"""Record the host, the interpreter and every client version this article measured."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"


def cmd(args: list[str]) -> str:
    done = subprocess.run(args, capture_output=True, text=True, timeout=30)
    return (done.stdout + done.stderr).strip()


def meminfo() -> dict:
    out = {}
    for line in open("/proc/meminfo", encoding="utf-8"):
        key, rest = line.split(":", 1)
        parts = rest.split()
        if key in ("MemTotal", "SwapTotal"):
            out[key] = int(parts[0]) // 1024
    return out


def main() -> None:
    import aiohttp
    import httpx
    import requests
    import urllib3
    import playwright

    curl_version = cmd(["curl", "--version"]).splitlines()[0]
    copyright_line = cmd(["curl", "--version"]).splitlines()[1]
    features = cmd(["curl", "--version"]).splitlines()[2]
    chromium = None
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        chromium = browser.version
        browser.close()

    record = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_compiler": platform.python_compiler(),
        "libc": " ".join(platform.libc_ver()),
        "cpus": os.cpu_count(),
        "uid": os.getuid(),
        "euid": os.geteuid(),
        "mem": meminfo(),
        "sysctl": {"tcp_syncookies": None},
        "rlimits": {},
        "versions": {
            "requests": requests.__version__, "httpx": httpx.__version__,
            "aiohttp": aiohttp.__version__, "urllib3": urllib3.__version__,
            "playwright": getattr(playwright, "__version__", "unknown"),
            "chromium": chromium,
        },
        "curl": {
            "version_line": curl_version, "copyright_line": copyright_line,
            "features_line": features, "version": curl_version.split()[1],
            "libcurl": [part for part in curl_version.split() if part.startswith("libcurl/")][0],
            "ssl": [part for part in curl_version.split() if part.startswith("OpenSSL/")][0],
        },
        "platform": platform.platform(),
    }
    import resource

    for name in ("RLIMIT_NOFILE", "RLIMIT_NPROC", "RLIMIT_AS", "RLIMIT_DATA"):
        soft, hard = resource.getrlimit(getattr(resource, name))
        record["rlimits"][name] = {"soft": soft, "hard": hard}
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record["versions"], indent=1))
    print(record["kernel"], record["python"], record["curl"]["version"])


if __name__ == "__main__":
    sys.exit(main())
