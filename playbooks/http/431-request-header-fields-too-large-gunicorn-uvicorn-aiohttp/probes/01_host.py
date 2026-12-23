"""Record the host, the library versions and the socket defaults the measurements run under."""
from __future__ import annotations

import asyncio.selector_events as sel
import importlib.metadata as md
import json
import os
import pathlib
import platform
import socket
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def read(path: str) -> str | None:
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return None


def number(path: str):
    text = read(path)
    try:
        return int(text)
    except (TypeError, ValueError):
        return text


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    record = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "libc": platform.libc_ver()[1],
        "cpus": os.cpu_count(),
        "platform": sys.platform,
        "executable": sys.executable,
        "prefix": sys.prefix,
        "versions": {name: md.version(name) for name in
                     ("gunicorn", "uvicorn", "aiohttp", "h11", "httptools", "starlette")},
        "rmem_default": number("/proc/sys/net/core/rmem_default"),
        "rmem_max": number("/proc/sys/net/core/rmem_max"),
        "wmem_default": number("/proc/sys/net/core/wmem_default"),
        "tcp_rmem": read("/proc/sys/net/ipv4/tcp_rmem"),
        "tcp_wmem": read("/proc/sys/net/ipv4/tcp_wmem"),
        "somaxconn": number("/proc/sys/net/core/somaxconn"),
        "loopback_mtu": read("/sys/class/net/lo/mtu"),
        "asyncio_max_size": getattr(sel._SelectorSocketTransport, "max_size", None),
        "page_size": os.sysconf("SC_PAGE_SIZE"),
    }
    sock = socket.socket()
    record["default_rcvbuf"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    record["default_sndbuf"] = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    sock.close()
    out = RESULTS / "01_host.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
