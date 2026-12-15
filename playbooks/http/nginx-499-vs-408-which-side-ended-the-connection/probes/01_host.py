"""What this host is, and what it can answer: the platform every other probe ran on."""
from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "sandbox"))

import os
import platform
import resource
import time

from measure import host_facts, write


def mem_kib() -> int:
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("MemTotal:"):
                return int(line.split()[1])
    return 0


def tcp_setting(name: str) -> str:
    try:
        with open(f"/proc/sys/net/ipv4/{name}", encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return "unavailable"


def main() -> None:
    facts = host_facts()
    facts.update({
        "mem_total_kib": mem_kib(),
        "python_implementation": platform.python_implementation(),
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "loopback": "127.0.0.1 over the loopback interface",
        "clock": "time.monotonic() for every duration on this page",
        "limits": {"open_files": resource.getrlimit(resource.RLIMIT_NOFILE)[0]},
        "tcp": {name: tcp_setting(name) for name in
                ("tcp_fin_timeout", "tcp_syn_retries", "tcp_rmem", "tcp_wmem")},
        "nginx": {"installed_here": False,
                  "source_read": "github.com/nginx/nginx, master",
                  "docs_read": "nginx.org/en/docs/http"},
        "vars": {name: os.environ.get(name) for name in ("TZ", "LANG")},
    })
    write("01_host", facts)
    print(facts)


if __name__ == "__main__":
    main()
