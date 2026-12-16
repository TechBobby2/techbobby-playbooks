"""The host, the server build and the defaults every measurement below starts from."""
from __future__ import annotations

import json
import os
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "01_host.json"


def mem_total_kb() -> int:
    for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            return int(line.split()[1])
    return 0


def main() -> None:
    import asyncpg

    bin_dir = pgprobe.bin_dir()
    client_version = subprocess.run([str(bin_dir / "psql"), "--version"], capture_output=True,
                                    text=True).stdout.strip()
    with pgprobe.Cluster("host") as cluster:
        record = {
            "kernel": platform.release(),
            "machine": platform.machine(),
            "python": sys.version.split()[0],
            "glibc": platform.libc_ver()[1] or platform.libc_ver()[0],
            "cpus": os.cpu_count(),
            "mem_total_kb": mem_total_kb(),
            "driver": {"asyncpg": asyncpg.__version__},
            "psql_client": client_version,
            "server_version": cluster.psql("SHOW server_version"),
            "server_version_num": int(cluster.psql("SHOW server_version_num")),
            "server_build": subprocess.run(
                [str(bin_dir / "postgres"), "--version"], capture_output=True,
                text=True).stdout.strip(),
            "defaults": {
                "max_connections": int(cluster.psql("SHOW max_connections")),
                "superuser_reserved_connections": int(
                    cluster.psql("SHOW superuser_reserved_connections")),
                "reserved_connections": int(cluster.psql("SHOW reserved_connections")),
                "idle_session_timeout": cluster.psql("SHOW idle_session_timeout"),
                "idle_in_transaction_session_timeout": cluster.psql(
                    "SHOW idle_in_transaction_session_timeout"),
                "statement_timeout": cluster.psql("SHOW statement_timeout"),
                "lock_timeout": cluster.psql("SHOW lock_timeout"),
                "tcp_keepalives_idle": int(cluster.psql("SHOW tcp_keepalives_idle")),
            },
            "transport": "TCP over loopback 127.0.0.1, trust authentication",
            "driver_settings": {"min_size_default": 10, "max_size_default": 10},
        }
    pgprobe.write_result("01_host.json", record)
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
