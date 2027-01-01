#!/usr/bin/env python3
"""Record the host, the HTTP clients and their versions for article 106."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"


def meminfo() -> dict:
    info = {}
    for line in open("/proc/meminfo", encoding="utf-8"):
        key, rest = line.split(":", 1)
        if key in ("MemTotal", "SwapTotal"):
            info[key] = int(rest.split()[0]) // 1024
    return info


def version_line(command: list[str]) -> str:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=10)
        return (done.stdout or done.stderr).strip().splitlines()[0]
    except Exception:                                                      # noqa: BLE001
        return "unavailable"


def module_version(name: str) -> str:
    try:
        module = __import__(name)
    except Exception:                                                      # noqa: BLE001
        return "unavailable"
    return str(getattr(module, "__version__", "unknown"))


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
        "mem": meminfo(),
        "requests": module_version("requests"),
        "httpx": module_version("httpx"),
        "urllib3": module_version("urllib3"),
        "aiohttp": module_version("aiohttp"),
        "curl": version_line(["curl", "--version"]),
        "openssl_cli": version_line(["openssl", "version"]),
        "curl_features": version_line(["curl", "--version"]).split(" ")[0:2],
        "socket_af": "AF_INET loopback 127.0.0.1, kernel-assigned ports",
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    record["curl_feature_line"] = subprocess.run(
        ["curl", "--version"], capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[1]
    OUT.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "machine", "python", "python_compiler", "libc", "cpus",
                       "requests", "httpx", "urllib3", "aiohttp", "curl", "openssl_cli")},
                     indent=1))


if __name__ == "__main__":
    main()
