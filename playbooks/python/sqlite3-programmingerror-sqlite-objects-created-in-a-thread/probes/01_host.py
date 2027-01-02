#!/usr/bin/env python3
"""Record the host, CPython, SQLite and FastAPI versions for article 107."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import sqlite3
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


def module_version(name: str) -> str:
    import importlib.metadata
    try:
        return importlib.metadata.version(name)
    except Exception:                                                      # noqa: BLE001
        return "unavailable"


def main() -> None:
    connection = sqlite3.connect(":memory:")
    options = [row[0] for row in connection.execute("PRAGMA compile_options")]
    connection.close()
    threadsafe = next(option for option in options if option.startswith("THREADSAFE="))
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
        "sqlite_version": sqlite3.sqlite_version,
        "sqlite_module_threadsafety": sqlite3.threadsafety,
        "sqlite_compile_threadsafe": threadsafe,
        "sqlite_mutex": next(option for option in options if "MUTEX" in option),
        "fastapi": module_version("fastapi"),
        "starlette": module_version("starlette"),
        "anyio": module_version("anyio"),
        "uvicorn": module_version("uvicorn"),
        "httpx": module_version("httpx"),
        "sqlalchemy": module_version("sqlalchemy"),
        "aiosqlite": module_version("aiosqlite"),
        "pytest": module_version("pytest"),
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    OUT.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "machine", "python", "python_compiler", "libc", "cpus",
                       "sqlite_version", "sqlite_module_threadsafety",
                       "sqlite_compile_threadsafe", "sqlite_mutex", "fastapi", "starlette",
                       "anyio", "uvicorn", "httpx", "sqlalchemy", "aiosqlite", "pytest")},
                      indent=1))


if __name__ == "__main__":
    main()
