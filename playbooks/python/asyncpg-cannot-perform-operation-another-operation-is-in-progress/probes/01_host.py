"""The host, the server build, the driver version and the defaults every measurement starts from.

    python3 probes/01_host.py    # writes results/01_host.json
"""
from __future__ import annotations

import inspect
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
    import asyncio
    import asyncpg

    bin_dir = pgprobe.bin_dir()
    client_version = subprocess.run([str(bin_dir / "psql"), "--version"], capture_output=True,
                                    text=True).stdout.strip()
    error_probe = asyncpg.exceptions.InterfaceError("probe")
    with pgprobe.Cluster("host") as cluster:
        pool_info = asyncio.run(_pool_info(cluster))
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
            "server_build": subprocess.run([str(bin_dir / "postgres"), "--version"],
                                           capture_output=True, text=True).stdout.strip(),
            "server_package": server_package(bin_dir),
            "connect_timeout_default": inspect.signature(asyncpg.connect).parameters[
                "timeout"].default,
            "command_timeout_default": str(inspect.signature(asyncpg.connect).parameters[
                "command_timeout"].default),
            "pool_default_min_size": inspect.signature(asyncpg.create_pool).parameters[
                "min_size"].default,
            "pool_default_max_size": inspect.signature(asyncpg.create_pool).parameters[
                "max_size"].default,
            "pool_default_max_queries": inspect.signature(asyncpg.create_pool).parameters[
                "max_queries"].default,
            "pool_default_max_inactive": inspect.signature(asyncpg.create_pool).parameters[
                "max_inactive_connection_lifetime"].default,
            "interface_error_is_postgres_error": isinstance(error_probe, asyncpg.PostgresError),
            "interface_error_has_sqlstate": hasattr(error_probe, "sqlstate"),
            "interface_error_mro": [cls.__name__ for cls in type(error_probe).__mro__],
            "pool_runtime": pool_info,
        }
        OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(record, ensure_ascii=False, indent=1))


async def _pool_info(cluster: "pgprobe.Cluster") -> dict:
    import asyncpg
    pool = await asyncpg.create_pool(cluster.uri())
    try:
        return {"min_size": pool.get_min_size(), "max_size": pool.get_max_size()}
    finally:
        await pool.close()


if __name__ == "__main__":
    main()
