"""Start a throwaway PostgreSQL cluster for one probe, and stop it again.

The server binaries are taken from ``$PG_BIN`` when set, otherwise from ``pg_ctl`` on
``PATH``, otherwise from the embedded ``pgserver`` wheel if it happens to be importable.
Every probe builds its own data directory under ``pgdata/`` so the settings of one probe
cannot leak into the next. Nothing here touches a cluster you already run.
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
PGDATA_ROOT = ROOT / "pgdata"

DEFAULTS = {
    "fsync": "off",
    "synchronous_commit": "off",
    "full_page_writes": "off",
    "autovacuum": "off",
    "shared_buffers": "16MB",
    "log_min_messages": "warning",
}


def bin_dir() -> pathlib.Path:
    env = os.environ.get("PG_BIN")
    if env:
        return pathlib.Path(env)
    found = shutil.which("pg_ctl")
    if found:
        return pathlib.Path(found).parent
    try:
        import pgserver  # type: ignore[import-not-found]
        candidate = pathlib.Path(pgserver.__file__).parent / "pginstall" / "bin"
        if (candidate / "pg_ctl").exists():
            return candidate
    except ImportError:
        pass
    raise SystemExit("no PostgreSQL server binaries: set PG_BIN to the directory holding pg_ctl")


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def preload_path() -> pathlib.Path | None:
    """The getpwuid shim: this sandbox image has no /etc/passwd for uid 1000."""
    env = os.environ.get("PGPROBE_PRELOAD")
    if env:
        return pathlib.Path(env)
    candidate = HERE / "fakepw.so"
    return candidate if candidate.exists() else None


def child_env() -> dict:
    env = dict(os.environ)
    preload = preload_path()
    if preload:
        env["LD_PRELOAD"] = str(preload)
    return env


class Cluster:
    """One private cluster: initdb, start with the given settings, stop on exit."""

    def __init__(self, name: str, settings: dict | None = None):
        self.name = name
        self.dir = PGDATA_ROOT / name
        self.port = free_port()
        self.settings = dict(DEFAULTS)
        self.settings.update(settings or {})
        self.bin = bin_dir()
        self.log = self.dir / "server.log"

    def _run(self, args: list[str], timeout: int = 120) -> subprocess.CompletedProcess:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              env=child_env())

    def start(self) -> "Cluster":
        if self.dir.exists():
            self.stop(quiet=True)
            shutil.rmtree(self.dir)
        self.dir.mkdir(parents=True)
        init = self._run([str(self.bin / "initdb"), "-D", str(self.dir), "--auth=trust",
                          "--auth-local=trust", "--encoding=utf8", "-U", "postgres", "--no-sync"])
        if init.returncode != 0:
            raise SystemExit(f"initdb failed: {init.stderr[-400:]}")
        options = " ".join(f"-c {key}={value}" for key, value in self.settings.items())
        # PostgreSQL refuses a Unix-socket path longer than 107 bytes, which a deep checkout
        # directory can exceed; the socket lives in the system temp directory instead.
        sockdir = pathlib.Path(tempfile.gettempdir()) / f"pgprobe-{os.getpid()}-{self.port}"
        sockdir.mkdir(parents=True, exist_ok=True)
        options += f" -p {self.port} -h 127.0.0.1 -k {sockdir}"
        start = self._run([str(self.bin / "pg_ctl"), "-w", "-D", str(self.dir), "-l",
                           str(self.log), "-o", options, "start"], timeout=120)
        if start.returncode != 0:
            tail = self.log.read_text(errors="replace")[-800:] if self.log.exists() else ""
            raise SystemExit(f"pg_ctl start failed: {start.stderr[-400:]}\n{tail}")
        return self

    def stop(self, quiet: bool = False) -> None:
        if not (self.dir / "postmaster.pid").exists():
            return
        done = self._run([str(self.bin / "pg_ctl"), "-D", str(self.dir), "-m", "immediate",
                          "-w", "stop"], timeout=60)
        if done.returncode != 0 and not quiet:
            print(f"pg_ctl stop: {done.stderr[-200:]}")

    def __enter__(self) -> "Cluster":
        return self.start()

    def __exit__(self, *exc) -> None:
        self.stop()

    def uri(self, user: str = "postgres", database: str = "postgres", password: str | None = None) -> str:
        auth = f"{user}:{password}" if password else user
        return f"postgresql://{auth}@127.0.0.1:{self.port}/{database}"

    def psql(self, sql: str, user: str = "postgres", database: str = "postgres") -> str:
        """Run SQL through psql with ON_ERROR_STOP, returning stdout."""
        done = subprocess.run([str(self.bin / "psql"), "-X", "-v", "ON_ERROR_STOP=1", "-At",
                               "-h", "127.0.0.1", "-p", str(self.port), "-U", user, "-d", database,
                               "-c", sql], capture_output=True, text=True, timeout=120,
                              env=child_env())
        if done.returncode != 0:
            raise SystemExit(f"psql failed: {done.stderr.strip()[:400]}")
        return done.stdout.strip()

    def version(self) -> str:
        return self.psql("SHOW server_version") + " | " + self.psql("SHOW server_version_num")


def write_result(name: str, payload: dict) -> pathlib.Path:
    path = RESULTS / name
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return path


def median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n == 0:
        return 0.0
    middle = n // 2
    if n % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def summarise(values: list[float]) -> dict:
    return {"median": round(median(values), 2), "min": round(min(values), 2),
            "max": round(max(values), 2), "n": len(values)}


def parse_kv(uri: str) -> dict:
    parts = urllib.parse.urlsplit(uri)
    return {"host": parts.hostname, "port": parts.port, "user": parts.username,
            "database": parts.path.lstrip("/")}


def wait_backends(cluster: Cluster, target: int = 0, timeout: float = 10.0,
                  user: str | None = None) -> int:
    """Wait until pg_stat_activity holds ``target`` client backends; return the last count.

    With ``user``, only backends of that role are counted, so a long-lived admin connection
    open in the caller does not keep the count above the target.
    """
    import asyncio
    import asyncpg

    query = ("SELECT count(*) FROM pg_stat_activity WHERE backend_type = 'client backend' "
             "AND pid <> pg_backend_pid()")

    async def poll() -> int:
        deadline = time.monotonic() + timeout
        count = -1
        while time.monotonic() < deadline:
            conn = await asyncpg.connect(cluster.uri(), timeout=10)
            if user:
                count = await conn.fetchval(query + " AND usename = $1", user)
            else:
                count = await conn.fetchval(query)
            await conn.close()
            if count <= target:
                return count
            await asyncio.sleep(0.05)
        return count

    return asyncio.run(poll())
