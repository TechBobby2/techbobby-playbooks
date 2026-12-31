#!/usr/bin/env python3
"""Record the host, the interpreter and the SQLite library the experiments ran on."""
from __future__ import annotations

import glob
import json
import os
import pathlib
import platform
import shutil
import sqlite3
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE.parent / "results" / "01_host.json"


def meminfo() -> dict:
    out = {}
    for line in open("/proc/meminfo", encoding="utf-8"):
        key, rest = line.split(":", 1)
        parts = rest.split()
        if key in ("MemTotal", "SwapTotal"):
            out[key] = int(parts[0]) // 1024
    return out


def sqlite_facts() -> dict:
    work = tempfile.mkdtemp(prefix="host-")
    path = os.path.join(work, "host.db")
    con = sqlite3.connect(path)
    facts = {
        "sqlite_version": sqlite3.sqlite_version,
        "sqlite3_module_version": sqlite3.version,
        "threadsafety": sqlite3.threadsafety,
        "journal_mode_default": con.execute("PRAGMA journal_mode").fetchone()[0],
        "page_size": con.execute("PRAGMA page_size").fetchone()[0],
        "foreign_keys_default": con.execute("PRAGMA foreign_keys").fetchone()[0],
        "recursive_triggers_default": con.execute("PRAGMA recursive_triggers").fetchone()[0],
        "busy_timeout_default": con.execute("PRAGMA busy_timeout").fetchone()[0],
        "compile_options": sorted(row[0] for row in con.execute("PRAGMA compile_options")),
        "tmpdir": tempfile.gettempdir(),
        "tmp_fstype": None,
    }
    con.close()
    for line in open("/proc/mounts", encoding="utf-8"):
        parts = line.split()
        if parts[1] == tempfile.gettempdir():
            facts["tmp_fstype"] = parts[2]
    os.remove(path)
    os.rmdir(work)
    return facts


def main() -> None:
    facts = sqlite_facts()
    record = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "python_compiler": platform.python_compiler(),
        "python_build": " ".join(platform.python_build()),
        "libc": " ".join(platform.libc_ver()),
        "cpus": os.cpu_count(),
        "uid": os.getuid(),
        "euid": os.geteuid(),
        "mem": meminfo(),
        "filesystem_encoding": sys.getfilesystemencoding(),
        "dont_write_bytecode": bool(sys.dont_write_bytecode),
        "executable": sys.executable,
        "platform": platform.platform(),
        "default_tz": os.environ.get("TZ", "(unset)"),
        "tzname": list(time.tzname),
        "switch_interval": sys.getswitchinterval(),
        "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "sqlite": facts["sqlite_version"],
        "sqlite3_module": facts["sqlite3_module_version"],
        "python313_installed": shutil.which("python3.13") is not None,
        "python313_path": shutil.which("python3.13") or "not found",
        "python_binaries": ", ".join(sorted(pathlib.Path(path).name for path in
                                             glob.glob("/usr/local/bin/python3*")
                                             + glob.glob("/usr/bin/python3*")
                                             if not path.endswith("-config"))),
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    record.update(facts)
    OUT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("kernel", "python", "python_compiler", "libc", "cpus", "sqlite",
                       "sqlite3_module", "threadsafety", "journal_mode_default",
                       "foreign_keys_default", "recursive_triggers_default",
                       "busy_timeout_default", "tmp_fstype")}, indent=1))


if __name__ == "__main__":
    main()
