"""The host and the client builds every figure in these records comes from."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

import aiohttp
import http.client
import httpx
import requests
import urllib3

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"


def kernel() -> str:
    return platform.release()


def libc() -> str:
    out = subprocess.run(["ldd", "--version"], capture_output=True, text=True)
    return (out.stdout or out.stderr).splitlines()[0].strip()


def main() -> None:
    report = {
        "kernel": kernel(),
        "machine": platform.machine(),
        "python": sys.version.split()[0],
        "python_build": sys.version,
        "libc": libc(),
        "cpus": os.cpu_count(),
        "mem_total_kib": int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024),
        "clients": {
            "http.client": sys.version.split()[0],
            "urllib3": urllib3.__version__,
            "requests": requests.__version__,
            "httpx": httpx.__version__,
            "h11": httpx.__version__ and __import__("h11").__version__,
            "aiohttp": aiohttp.__version__,
        },
        "loopback": "127.0.0.1, no TLS",
        "requests_default_retries": requests.adapters.DEFAULT_RETRIES,
        "httpx_translations": sorted(name for name in dir(httpx)
                                     if name.endswith("Error") or name.endswith("Timeout")),
        "http_client_module": http.client.__file__,
        "limits": {
            "tcp_syn_retries": open("/proc/sys/net/ipv4/tcp_syn_retries").read().strip(),
        },
    }
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
