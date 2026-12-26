"""Shared helpers for the 413 probes: a counted backend, an nginx launcher and JSON helpers."""
from __future__ import annotations

import json
import pathlib
import re
import socket
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
SCRATCH = ROOT / "scratch"
NGINX_BIN = pathlib.Path("/workspace/.tmp/nginx_pkg/root/usr/sbin/nginx")
BACKEND_SCRIPT = HERE / "nginx_backend.py"
NGINX_PREFIX = SCRATCH / "nginx"


def normalize(text: str) -> str:
    text = re.sub(r"0x[0-9a-fA-F]+", "0xADDR", text)
    text = text.replace(str(SCRATCH), "<scratch>")
    return text


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def wait_port(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return
        except OSError:
            time.sleep(0.05)
    raise RuntimeError(f"port {port} did not open")


def wait_http(port: int, timeout: float = 5.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/count", timeout=0.5) as response:
                if response.status == 200:
                    return
        except Exception:                                      # noqa: BLE001
            time.sleep(0.05)
    raise RuntimeError(f"backend on {port} did not answer")


def repeat(fn, runs: int = 5) -> dict:
    samples = [fn() for _ in range(runs)]
    base = json.dumps(samples[0], sort_keys=True, ensure_ascii=False)
    identical = sum(1 for sample in samples
                    if json.dumps(sample, sort_keys=True, ensure_ascii=False) == base)
    record = dict(samples[0])
    record["identical_runs"] = identical
    record["runs"] = runs
    return record


def save(name: str, payload: dict) -> pathlib.Path:
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / name
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


def prep_dirs() -> None:
    for name in ("logs", "body", "proxy", "fastcgi", "uwsgi", "scgi"):
        (NGINX_PREFIX / name).mkdir(parents=True, exist_ok=True)


class Backend:
    def __init__(self) -> None:
        self.port = free_port()
        self.proc: subprocess.Popen | None = None

    def __enter__(self) -> "Backend":
        self.proc = subprocess.Popen([sys.executable, str(BACKEND_SCRIPT), str(self.port)],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_http(self.port)
        return self

    def hits(self) -> int:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/count",
                                    timeout=2) as response:
            return json.loads(response.read().decode())["hits"]

    def reset(self) -> None:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/reset",
                                    timeout=2) as response:
            response.read()

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()


NGINX_CONF = """worker_processes 1;
pid {prefix}/nginx.pid;
error_log {prefix}/logs/error.log info;
events {{ worker_connections 64; }}
http {{
  access_log off;
  client_body_temp_path {prefix}/body;
  proxy_temp_path {prefix}/proxy;
  fastcgi_temp_path {prefix}/fastcgi;
  uwsgi_temp_path {prefix}/uwsgi;
  scgi_temp_path {prefix}/scgi;
  server {{
    listen 127.0.0.1:{port};
    {server_conf}
    {extra}
    location / {{ proxy_pass http://127.0.0.1:{backend_port}; proxy_set_header Host $host; {loc} }}
    location @too_large {{ default_type application/json; return 413 '{{"error":"payload_too_large","limit_bytes":1048576}}'; }}
  }}
}}
"""


class Nginx:
    def __init__(self, backend_port: int, port: int | None = None,
                 server_conf: str = "client_max_body_size 1m;", extra: str = "",
                 loc: str = "") -> None:
        self.backend_port = backend_port
        self.port = port or free_port()
        self.server_conf = server_conf
        self.extra = extra
        self.loc = loc
        self.proc: subprocess.Popen | None = None
        prep_dirs()
        self.conf = NGINX_PREFIX / "nginx.conf"
        self.log = NGINX_PREFIX / "logs" / "error.log"

    def __enter__(self) -> "Nginx":
        self.conf.write_text(NGINX_CONF.format(prefix=NGINX_PREFIX, port=self.port,
                                               backend_port=self.backend_port,
                                               server_conf=self.server_conf,
                                               extra=self.extra, loc=self.loc),
                             encoding="utf-8")
        self.log.write_text("", encoding="utf-8")
        check = subprocess.run([str(NGINX_BIN), "-p", str(NGINX_PREFIX), "-c", str(self.conf),
                                "-t"], capture_output=True, text=True)
        if check.returncode != 0:
            raise RuntimeError("nginx config rejected: " + check.stderr)
        self.proc = subprocess.Popen([str(NGINX_BIN), "-p", str(NGINX_PREFIX), "-c", str(self.conf),
                                      "-g", "daemon off;"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_port(self.port)
        return self

    def log_text(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def __exit__(self, *_exc) -> None:
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            time.sleep(0.1)
