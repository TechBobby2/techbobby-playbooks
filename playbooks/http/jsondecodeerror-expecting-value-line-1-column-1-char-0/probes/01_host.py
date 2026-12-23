"""Record the host, interpreter and library versions the measurements run under."""
from __future__ import annotations

import importlib.metadata as md
import json
import locale
import os
import pathlib
import platform
import sys

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"

PACKAGES = ("httpx", "requests", "fastapi", "starlette", "flask", "pydantic", "uvicorn",
            "gunicorn")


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
        "versions": {name: md.version(name) for name in PACKAGES},
        "default_encoding": sys.getdefaultencoding(),
        "filesystem_encoding": sys.getfilesystemencoding(),
        "preferred_encoding": locale.getpreferredencoding(False),
        "locale": locale.getlocale(),
        "utf8_mode": sys.flags.utf8_mode,
        "page_size": os.sysconf("SC_PAGE_SIZE"),
    }
    out = RESULTS / "01_host.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
