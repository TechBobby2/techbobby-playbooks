"""The host the numbers were produced on: versions, kernel, and the client libraries."""
from __future__ import annotations

import json
import os
import platform
import socket
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(HERE, "results", "01_host.json")


def main() -> None:
    import aiohttp
    import websockets

    record = {
        "kernel": platform.release(),
        "python": sys.version.split()[0],
        "glibc": platform.libc_ver()[1] or platform.libc_ver()[0],
        "cpus": os.cpu_count(),
        "hostname_class": socket.gethostname().split(".")[0][:3],
        "clients": {
            "websockets": websockets.__version__,
            "aiohttp": aiohttp.__version__,
            "wsproto": _version("wsproto"),
            "h11": _version("h11"),
        },
        "loop": "asyncio, default selector loop",
    }
    with open(OUT, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print(json.dumps(record, sort_keys=True))


def _version(name: str) -> str:
    try:
        module = __import__(name)
    except ImportError:
        return "absent"
    return getattr(module, "__version__", "unknown")


if __name__ == "__main__":
    main()
