"""Record the host, interpreter, stack limits and defaults the measurements run under."""
from __future__ import annotations

import json
import locale
import os
import pathlib
import platform
import resource
import sys
import threading

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    inf = resource.RLIM_INFINITY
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
        "recursion_limit": sys.getrecursionlimit(),
        "thread_stack_setting": threading.stack_size(),
        "stack_soft_bytes": None if soft == inf else soft,
        "stack_hard_bytes": None if hard == inf else hard,
        "stack_soft_kib": None if soft == inf else soft // 1024,
        "stack_hard_kib": None if hard == inf else hard // 1024,
        "malloc_trim": hasattr(__import__("ctypes").CDLL("libc.so.6"), "malloc_trim"),
        "utf8_mode": sys.flags.utf8_mode,
        "default_encoding": sys.getdefaultencoding(),
        "locale": locale.getlocale(),
    }
    out = RESULTS / "01_host.json"
    out.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(record, ensure_ascii=False))


if __name__ == "__main__":
    main()
