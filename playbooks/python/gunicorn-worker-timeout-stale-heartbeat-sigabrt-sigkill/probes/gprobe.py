"""Shared harness for the gunicorn worker-timeout probes.

Every probe starts its own gunicorn on 127.0.0.1 with a free port, keeps a monotonic
timestamp for each line the master and workers write, and stops the process tree on exit.
"""
from __future__ import annotations

import http.client
import json
import os
import pathlib
import re
import signal
import socket
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
APP_DIR = HERE

PORT_LINE = re.compile(r"Listening at: http://127\.0\.0\.1:(\d+)")
BOOT_LINE = re.compile(r"Booting worker with pid: (\d+)")


def _reader(stream, events: list, lock: threading.Lock) -> None:
    for raw in iter(stream.readline, ""):
        moment = time.monotonic()
        line = raw.rstrip("\n")
        with lock:
            events.append({"t": moment, "line": line})
    stream.close()


class Server:
    """One gunicorn master with its log lines timestamped as they arrive."""

    def __init__(self, app: str = "wsgi_app:app", *, timeout=1.0, graceful_timeout=30.0,
                 workers: int = 1, worker_class: str | None = None, threads: int | None = None,
                 preload: bool = False, extra: list[str] | None = None,
                 env: dict | None = None, cwd: pathlib.Path | None = None) -> None:
        self.app = app
        self.timeout = timeout
        self.graceful_timeout = graceful_timeout
        self.workers = workers
        self.worker_class = worker_class
        self.threads = threads
        self.preload = preload
        self.extra = extra or []
        self.env = env or {}
        self.cwd = cwd or APP_DIR
        self.proc: subprocess.Popen | None = None
        self.events: list[dict] = []
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None
        self.port = 0
        self.started_at = 0.0
        self.stopped_at = 0.0

    # ------------------------------------------------------------------ lifecycle
    def command(self) -> list[str]:
        cmd = [sys.executable, "-m", "gunicorn",
               "--bind", "127.0.0.1:0",
               "--workers", str(self.workers),
               "--timeout", str(int(self.timeout)),
               "--graceful-timeout", str(int(self.graceful_timeout)),
               "--log-level", "info"]
        if self.worker_class:
            cmd += ["--worker-class", self.worker_class]
        if self.threads is not None:
            cmd += ["--threads", str(self.threads)]
        if self.preload:
            cmd.append("--preload")
        cmd.extend(self.extra)
        cmd.append(self.app)
        return cmd

    def start(self) -> "Server":
        env = dict(os.environ)
        env["PYTHONUNBUFFERED"] = "1"
        env.update({key: str(value) for key, value in self.env.items()})
        self.started_at = time.monotonic()
        self.proc = subprocess.Popen(self.command(), cwd=self.cwd, env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, bufsize=1)
        self.thread = threading.Thread(target=_reader,
                                       args=(self.proc.stdout, self.events, self.lock),
                                       daemon=True)
        self.thread.start()
        return self

    def stop(self, sig: int = signal.SIGTERM, wait: float = 5.0) -> None:
        if self.proc is None:
            return
        if self.proc.poll() is None:
            try:
                os.kill(self.proc.pid, sig)
            except ProcessLookupError:
                pass
            try:
                self.proc.wait(timeout=wait)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    self.proc.kill()
                self.proc.wait(timeout=3)
        self.stopped_at = time.monotonic()
        if self.thread is not None:
            self.thread.join(timeout=2)
        # Reap any worker that outlived the master.
        for pid in self.worker_pids():
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass

    # ------------------------------------------------------------------ log access
    def snapshot(self) -> list[dict]:
        with self.lock:
            return list(self.events)

    def find(self, needle: str, after: float = 0.0, start: int = 0) -> dict | None:
        with self.lock:
            events = list(self.events)
        for index in range(start, len(events)):
            event = events[index]
            if event["t"] >= after and needle in event["line"]:
                return event
        return None

    def find_all(self, needle: str, after: float = 0.0) -> list[dict]:
        return [event for event in self.snapshot() if event["t"] >= after and needle in event["line"]]

    def wait(self, needle: str, timeout: float = 10.0, after: float = 0.0) -> dict | None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            event = self.find(needle, after=after)
            if event is not None:
                return event
            if self.proc is not None and self.proc.poll() is not None:
                # Give the reader thread a moment to drain what the pipe still holds.
                time.sleep(0.05)
                return self.find(needle, after=after)
            time.sleep(0.01)
        return None

    def wait_port(self, timeout: float = 10.0) -> int:
        event = self.wait("Listening at: http://127.0.0.1:", timeout=timeout)
        if event is None:
            raise RuntimeError("gunicorn never logged its listening address")
        match = PORT_LINE.search(event["line"])
        if not match:
            raise RuntimeError(f"unexpected listening line: {event['line']!r}")
        self.port = int(match.group(1))
        return self.port

    def worker_pids(self) -> list[int]:
        return [int(match.group(1)) for event in self.snapshot()
                for match in [BOOT_LINE.search(event["line"])] if match]

    def wait_ready(self, timeout: float = 10.0) -> float:
        """Wait until /ok answers 200; returns the monotonic moment it first did."""
        self.wait_port(timeout=timeout)
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            response = self.get("/ok", timeout=2.0)
            if response["status"] == 200:
                return response["done_at"]
            last = response
            time.sleep(0.03)
        raise RuntimeError(f"server never became ready: {last}")

    # ------------------------------------------------------------------ requests
    def get(self, path: str, timeout: float = 15.0) -> dict:
        sent = time.monotonic()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            body = response.read()
            done = time.monotonic()
            return {"status": response.status, "length": len(body), "body": body[:200].decode(
                "utf-8", "replace"), "error": None, "sent_at": sent, "done_at": done,
                "elapsed_ms": round((done - sent) * 1000, 1)}
        except Exception as exc:  # noqa: BLE001 - every failure mode is a measured outcome
            done = time.monotonic()
            return {"status": None, "length": 0, "body": "", "error": type(exc).__name__,
                    "detail": str(exc)[:160], "sent_at": sent, "done_at": done,
                    "elapsed_ms": round((done - sent) * 1000, 1)}
        finally:
            conn.close()

    def raw_get(self, path: str, timeout: float = 15.0) -> dict:
        """Send a GET over a plain socket and read until EOF, reset or timeout."""
        sent = time.monotonic()
        sock = socket.create_connection(("127.0.0.1", self.port), timeout=timeout)
        sock.settimeout(timeout)
        request = f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
        sock.sendall(request.encode())
        chunks = []
        ending = "eof"
        try:
            while True:
                data = sock.recv(65536)
                if not data:
                    ending = "eof"
                    break
                chunks.append(data)
        except ConnectionResetError:
            ending = "reset"
        except socket.timeout:
            ending = "timeout"
        finally:
            done = time.monotonic()
            sock.close()
        data = b"".join(chunks)
        return {"bytes": len(data), "ending": ending, "sent_at": sent, "done_at": done,
                "elapsed_ms": round((done - sent) * 1000, 1), "head": data[:120].decode(
                    "latin-1", "replace")}

    # ------------------------------------------------------------------ heartbeat file
    def heartbeat_path(self, pid: int) -> str | None:
        fd_dir = f"/proc/{pid}/fd"
        try:
            names = os.listdir(fd_dir)
        except OSError:
            return None
        for name in names:
            try:
                target = os.readlink(f"{fd_dir}/{name}")
            except OSError:
                continue
            if "wgunicorn-" in target:
                return f"{fd_dir}/{name}"
        return None

    def heartbeat_mtime(self, pid: int) -> float | None:
        path = self.heartbeat_path(pid)
        if path is None:
            return None
        try:
            return os.stat(path).st_mtime
        except OSError:
            return None

    @staticmethod
    def worker_rss_kb(pid: int) -> int | None:
        try:
            for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
        except OSError:
            return None
        return None


def relative(events: list[dict], t0: float) -> list[dict]:
    return [{"ms": round((event["t"] - t0) * 1000, 1), "line": event["line"]} for event in events]


def median(values: list[float]):
    ordered = sorted(values)
    if not ordered:
        return None
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2.0


def summarize(values: list) -> dict | None:
    clean = [value for value in values if value is not None]
    if not clean:
        return None
    return {"median": round(median(clean), 1), "min": round(min(clean), 1),
            "max": round(max(clean), 1), "n": len(clean), "values": [
                round(value, 1) if isinstance(value, float) else value for value in values]}


def write_result(name: str, record: dict) -> None:
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / name).write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8")
