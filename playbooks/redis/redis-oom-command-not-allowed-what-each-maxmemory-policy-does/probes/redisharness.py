"""Start and stop a throwaway redis-server for one measurement.

Every probe imports this, so the binary, the socket path and the shutdown path are the same in
all of them. Paths are absolute: redis-server resolves ``unixsocket`` and ``dbfilename`` against
``dir``, and a relative path there silently puts the socket somewhere else.
"""
from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import time

import redis

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
BIN = ROOT / "vendor" / "pkg" / "redislite" / "bin" / "redis-server"
RUNS = ROOT / "scratch" / "servers"


class Server:
    """A redis-server on a unix socket, gone when the block ends."""

    def __init__(self, name: str, *config: str):
        self.dir = (RUNS / name).resolve()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sock = str(self.dir / "r.sock")
        if os.path.exists(self.sock):
            os.unlink(self.sock)
        argv = [str(BIN), "--port", "0", "--unixsocket", self.sock, "--save", "",
                "--appendonly", "no", "--dir", str(self.dir),
                "--logfile", str(self.dir / "r.log"), *config]
        self.proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        for _ in range(200):
            if os.path.exists(self.sock) and self._pingable():
                break
            time.sleep(0.02)
        else:
            raise RuntimeError(f"{name}: server did not come up: "
                               + (self.dir / "r.log").read_text()[-400:])
        self.client = redis.Redis(unix_socket_path=self.sock, socket_timeout=20)

    def _pingable(self) -> bool:
        try:
            probe = redis.Redis(unix_socket_path=self.sock, socket_timeout=2)
            return bool(probe.ping())
        except Exception:
            return False

    def raw_reply(self, command: str) -> str:
        """The reply as the wire carries it, before a client library maps it to a class."""
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(5)
        sock.connect(self.sock)
        try:
            sock.sendall(command.encode() + b"\r\n")
            return sock.recv(4096).decode("utf-8", "replace").strip()
        finally:
            sock.close()

    def __enter__(self) -> "Server":
        return self

    def __exit__(self, *exc) -> None:
        self.proc.terminate()
        try:
            self.proc.wait(10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(10)


class TcpServer(Server):
    """The same server on a loopback port, for replication: a replica dials TCP, not a socket."""

    def __init__(self, name: str, port: int, *config: str):
        self.dir = (RUNS / name).resolve()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sock = None
        self.port = port
        argv = [str(BIN), "--port", str(port), "--bind", "127.0.0.1", "--save", "",
                "--appendonly", "no", "--dir", str(self.dir),
                "--logfile", str(self.dir / "r.log"), *config]
        self.proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
        for _ in range(200):
            if self._pingable():
                break
            time.sleep(0.02)
        else:
            raise RuntimeError(f"{name}: server did not come up: "
                               + (self.dir / "r.log").read_text()[-400:])
        self.client = redis.Redis(host="127.0.0.1", port=port, socket_timeout=20)

    def _pingable(self) -> bool:
        try:
            probe = redis.Redis(host="127.0.0.1", port=self.port, socket_timeout=2)
            return bool(probe.ping())
        except Exception:
            return False


def fill(client: redis.Redis, value: bytes, limit: int = 40000, prefix: str = "k") -> dict:
    """Write keys of one size until the server answers with an error, or the limit is reached."""
    written = 0
    error = None
    error_class = None
    for index in range(limit):
        try:
            client.set(f"{prefix}{index}", value)
            written += 1
        except Exception as exc:  # noqa: BLE001 - the error is the measurement
            error = str(exc)
            error_class = type(exc).__name__
            break
    return {"written": written, "error": error, "error_class": error_class}


def memory(client: redis.Redis) -> dict:
    info = client.info("memory")
    return {key: info[key] for key in
            ("used_memory", "used_memory_human", "used_memory_dataset", "used_memory_dataset_perc",
             "used_memory_overhead", "used_memory_startup", "used_memory_peak", "maxmemory",
             "maxmemory_policy", "mem_allocator", "used_memory_rss", "mem_fragmentation_ratio",
             "mem_not_counted_for_evict", "allocator_frag_ratio", "total_system_memory")}


def stats(client: redis.Redis) -> dict:
    info = client.info("stats")
    return {key: info[key] for key in
            ("evicted_keys", "expired_keys", "keyspace_hits", "keyspace_misses",
             "total_error_replies", "total_commands_processed", "rejected_connections")}


def errorstats(client: redis.Redis) -> dict:
    return {key.replace("errorstat_", ""): value["count"]
            for key, value in client.info("errorstats").items()}


def commandstats(client: redis.Redis, name: str) -> dict:
    return client.info("commandstats").get(f"cmdstat_{name}", {})
