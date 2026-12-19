"""The host, the server build and the lock defaults every measurement below starts from."""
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


def server_package(bin_dir: pathlib.Path) -> dict:
    """The package the server binaries came from, when they sit inside an installed wheel."""
    try:
        from importlib import metadata
        import pgserver
        root = pathlib.Path(pgserver.__file__).resolve().parent
        if root in bin_dir.resolve().parents:
            return {"name": "pgserver", "version": metadata.version("pgserver"),
                    "bundled": True, "bin_dir": str(bin_dir.resolve())}
    except Exception:  # noqa: BLE001 - binaries from $PG_BIN or PATH belong to no wheel
        pass
    return {"name": None, "version": None, "bundled": False, "bin_dir": str(bin_dir)}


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
            "server_package": server_package(bin_dir),
            "defaults": {
                "deadlock_timeout": cluster.psql("SHOW deadlock_timeout"),
                "deadlock_timeout_ms": int(cluster.psql(
                    "SELECT setting FROM pg_settings WHERE name = 'deadlock_timeout'")),
                "lock_timeout": cluster.psql("SHOW lock_timeout"),
                "statement_timeout": cluster.psql("SHOW statement_timeout"),
                "idle_in_transaction_session_timeout": cluster.psql(
                    "SHOW idle_in_transaction_session_timeout"),
                "log_lock_waits": cluster.psql("SHOW log_lock_waits"),
                "log_min_messages": cluster.psql("SHOW log_min_messages"),
                "log_line_prefix": cluster.psql("SHOW log_line_prefix"),
                "max_locks_per_transaction": int(cluster.psql("SHOW max_locks_per_transaction")),
                "max_connections": int(cluster.psql("SHOW max_connections")),
                "server_encoding": cluster.psql("SHOW server_encoding"),
                "block_size": int(cluster.psql("SHOW block_size")),
                "max_prepared_transactions": int(cluster.psql("SHOW max_prepared_transactions")),
            },
            "transport": "TCP over loopback 127.0.0.1, trust authentication",
        }
    pgprobe.write_result("01_host.json", record)
    print(json.dumps(record, indent=1))


if __name__ == "__main__":
    main()
