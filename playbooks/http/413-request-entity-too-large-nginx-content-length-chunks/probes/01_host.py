"""Record the host, server versions and configured defaults behind every cell.

    python3 probes/01_host.py    # writes results/01_host.json
"""
from __future__ import annotations

import importlib.metadata as md
import inspect
import json
import os
import pathlib
import platform
import re
import socket
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
NGINX = pathlib.Path("/workspace/.tmp/nginx_pkg/root/usr/sbin/nginx")


def version(name: str) -> str:
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return "not-installed"


def nginx_version() -> str:
    done = subprocess.run([str(NGINX), "-v"], capture_output=True, text=True)
    match = re.search(r"nginx/([\d.]+)", done.stderr + done.stdout)
    return match.group(1) if match else "not-installed"


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    from aiohttp import web
    from starlette.formparsers import MultiPartParser
    signature = inspect.signature(MultiPartParser.__init__)
    app = web.Application()
    sock = socket.socket()
    rcvbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF)
    sndbuf = sock.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)
    sock.close()
    record = {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "compiler": platform.python_compiler(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "libc": platform.libc_ver()[1],
        "cpus": os.cpu_count(),
        "platform": sys.platform,
        "executable": sys.executable,
        "euid": os.geteuid(),
        "page_size": os.sysconf("SC_PAGE_SIZE"),
        "default_rcvbuf": rcvbuf,
        "default_sndbuf": sndbuf,
        "nginx_version": nginx_version(),
        "versions": {name: version(name) for name in
                     ("aiohttp", "starlette", "fastapi", "uvicorn", "gunicorn", "httptools",
                      "uvloop", "h11", "httpx", "python-multipart", "pytest", "pyflakes")},
        "aiohttp_default_client_max_size": app._client_max_size,
        "starlette_default_max_part_size": signature.parameters["max_part_size"].default,
        "starlette_spool_max_size": MultiPartParser.spool_max_size,
        "starlette_class_max_part_size": MultiPartParser.max_part_size,
        "nginx_binary_sha256": __import__("hashlib").sha256(NGINX.read_bytes()).hexdigest(),
    }
    out = RESULTS / "01_host.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
