"""Record the host facts the article quotes: kernel, Python, client versions and features.

    python3 probes/01_host.py     # writes results/01_host.json
"""
from __future__ import annotations

import ctypes
import hashlib
import importlib.util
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


def module_present(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def main() -> None:
    sys.path.insert(0, str(HERE))
    import cells  # noqa: E402
    import clients  # noqa: E402

    uname = os.uname()
    libc = ctypes.CDLL(None)
    libc.gnu_get_libc_version.restype = ctypes.c_char_p
    glibc = libc.gnu_get_libc_version().decode()
    curl_lines = subprocess.run(["curl", "--version"], capture_output=True, text=True).stdout.splitlines()
    curl_version = curl_lines[0]
    curl_features = next((line.split(":", 1)[1].strip() for line in curl_lines
                          if line.startswith("Features:")), "")
    payload = cells.PAYLOAD
    record = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": f"{uname.sysname} {uname.release} {uname.machine}",
        "kernel": uname.release,
        "machine": uname.machine,
        "libc": glibc,
        "cpus": os.cpu_count(),
        "python_compiler": platform.python_compiler(),
        "clients": clients.VERSIONS,
        "curl_version": curl_version,
        "curl_features": curl_features,
        "curl_brotli": "brotli" in curl_features.lower(),
        "curl_zstd": "zstd" in curl_features.lower(),
        "python_brotli": module_present("brotli"),
        "python_brotlicffi": module_present("brotlicffi"),
        "python_zstandard": module_present("zstandard"),
        "aiohttp_brotli": module_present("brotli") or module_present("brotlicffi"),
        "aiohttp_zstd": module_present("backports.zstd"),
        "http_proxy": os.environ.get("http_proxy") or os.environ.get("HTTP_PROXY") or "",
        "payload_len": len(payload),
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "cells": len(cells.CELLS),
        "groups": cells.grouping(),
        "loopback": "127.0.0.1",
    }
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
