"""Record the host, interpreter, event-loop policy and library versions the measurements run under."""
from __future__ import annotations

import asyncio
import importlib.metadata as md
import json
import locale
import os
import pathlib
import platform
import resource
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def version(name: str) -> str:
    try:
        return md.version(name)
    except md.PackageNotFoundError:
        return "not-installed"


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    inf = resource.RLIM_INFINITY
    loop = asyncio.new_event_loop()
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
        "loop_policy": type(asyncio.get_event_loop_policy()).__name__,
        "loop_class": type(loop).__name__,
        "loop_module": type(loop).__module__,
        "default_executor_max_workers": min(32, (os.cpu_count() or 1) + 4),
        "stack_soft_bytes": None if soft == inf else soft,
        "stack_hard_bytes": None if hard == inf else hard,
        "stack_soft_kib": None if soft == inf else soft // 1024,
        "utf8_mode": sys.flags.utf8_mode,
        "default_encoding": sys.getdefaultencoding(),
        "locale": locale.getlocale(),
        "packages": {name: version(name) for name in
                     ("aiohttp", "httpx", "httpcore", "anyio", "uvicorn", "gunicorn",
                      "fastapi", "starlette", "uvloop", "pytest", "pyflakes")},
    }
    loop.close()
    out = RESULTS / "01_host.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
