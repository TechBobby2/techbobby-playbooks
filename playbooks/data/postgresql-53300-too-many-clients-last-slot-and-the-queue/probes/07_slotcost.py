"""What one slot costs: the time to open a connection and the memory each backend holds.

Cluster: max_connections=64, superuser_reserved_connections=2. Five runs open 32 sequential
application connections, timing each connect and reading the backend's VmRSS, Pss and
Private_Dirty from /proc after the connection is ready. The postmaster's own RSS is recorded
at the wall of the run.
"""
from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import asyncpg  # noqa: E402
import pgprobe  # noqa: E402

OUT = pgprobe.RESULTS / "07_slotcost.json"
RUNS = 5
MAX_CONNECTIONS = 64
SUPERUSER_RESERVED = 2
CONNECTIONS = 32


def proc_mem(pid: int) -> dict:
    status = pathlib.Path(f"/proc/{pid}/status").read_text()
    rss_kb = 0
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            rss_kb = int(line.split()[1])
    rollup = pathlib.Path(f"/proc/{pid}/smaps_rollup").read_text()
    pss_kb = private_dirty_kb = 0
    for line in rollup.splitlines():
        if line.startswith("Pss:"):
            pss_kb = int(line.split()[1])
        elif line.startswith("Private_Dirty:"):
            private_dirty_kb = int(line.split()[1])
    return {"rss_kb": rss_kb, "pss_kb": pss_kb, "private_dirty_kb": private_dirty_kb}


async def one_run(cluster: pgprobe.Cluster, dsn: str) -> dict:
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
    postmaster_pid = int((cluster.dir / "postmaster.pid").read_text().splitlines()[0])
    postmaster = proc_mem(postmaster_pid)
    held = []
    connect_ms = []
    rss = []
    pss = []
    private = []
    for _ in range(CONNECTIONS):
        started = time.perf_counter()
        conn = await asyncpg.connect(dsn, timeout=10)
        connect_ms.append((time.perf_counter() - started) * 1000.0)
        pid = await conn.fetchval("SELECT pg_backend_pid()")
        memory = proc_mem(pid)
        rss.append(memory["rss_kb"])
        pss.append(memory["pss_kb"])
        private.append(memory["private_dirty_kb"])
        held.append(conn)
    total_rss_kb = sum(rss)
    for conn in held:
        await conn.close()
    await asyncio.to_thread(pgprobe.wait_backends, cluster, 0)
    return {"connect_ms": connect_ms, "rss_kb": rss, "pss_kb": pss,
            "private_dirty_kb": private, "postmaster_rss_kb": postmaster["rss_kb"],
            "total_rss_kb": total_rss_kb}


async def main() -> None:
    settings = {"max_connections": MAX_CONNECTIONS,
                "superuser_reserved_connections": SUPERUSER_RESERVED,
                "reserved_connections": 0, "shared_buffers": "16MB"}
    with pgprobe.Cluster("slotcost", settings) as cluster:
        cluster.psql("CREATE ROLE app LOGIN")
        cluster.psql("CREATE DATABASE appdb OWNER app")
        dsn = cluster.uri(user="app", database="appdb")
        runs = []
        for _ in range(RUNS):
            runs.append(await one_run(cluster, dsn))
            print("run", len(runs[-1]["connect_ms"]), "connections",
                  "median connect ms", round(pgprobe.median(runs[-1]["connect_ms"]), 2),
                  "median rss kB", pgprobe.median(runs[-1]["rss_kb"]))
        all_connect = [v for run in runs for v in run["connect_ms"]]
        all_rss = [v for run in runs for v in run["rss_kb"]]
        all_pss = [v for run in runs for v in run["pss_kb"]]
        all_private = [v for run in runs for v in run["private_dirty_kb"]]
        payload = {
            "config": {"max_connections": MAX_CONNECTIONS,
                       "superuser_reserved_connections": SUPERUSER_RESERVED,
                       "connections_per_run": CONNECTIONS, "shared_buffers": "16MB",
                       "server_version": cluster.psql("SHOW server_version")},
            "runs_each": RUNS,
            "connect_ms": pgprobe.summarise(all_connect),
            "backend_rss_kb": pgprobe.summarise(all_rss),
            "backend_pss_kb": pgprobe.summarise(all_pss),
            "backend_private_dirty_kb": pgprobe.summarise(all_private),
            "postmaster_rss_kb": pgprobe.summarise([r["postmaster_rss_kb"] for r in runs]),
            "total_rss_kb_at_32": pgprobe.summarise([r["total_rss_kb"] for r in runs]),
            "runs": runs,
        }
        pgprobe.write_result("07_slotcost.json", payload)
        print(json.dumps({k: v for k, v in payload.items() if k != "runs"}, indent=1))


if __name__ == "__main__":
    asyncio.run(main())
