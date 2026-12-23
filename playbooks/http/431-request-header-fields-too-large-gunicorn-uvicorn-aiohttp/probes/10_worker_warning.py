"""What gunicorn -k UvicornWorker writes to stderr about uvicorn.workers being deprecated.

Runs the worker three ways: the log level the probes use (error), info, and info with Python's
default warnings turned on (PYTHONWARNINGS=default). Records the stderr each start wrote and
whether a deprecation warning appeared.
"""
from __future__ import annotations

import json
import os
import pathlib
import socket
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
sys.path.insert(0, str(HERE))

import common  # noqa: E402


def run_once(extra_env: dict | None = None, log_level: str = "error") -> dict:
    common.write_apps()
    port = common.free_port()
    cmd = common.command("gunicorn_uvicorn_worker", port)
    if log_level != "error":
        index = cmd.index("--log-level")
        cmd[index + 1] = log_level
    env = dict(os.environ, PYTHONPATH=str(common.APPS))
    if extra_env:
        env.update(extra_env)
    proc = subprocess.Popen(cmd, cwd=str(common.APPS), env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ready = False
    end = time.time() + 20
    while time.time() < end and proc.poll() is None:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                ready = True
                break
        except OSError:
            time.sleep(0.05)
    status = None
    if ready:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
                sock.settimeout(2)
                sock.sendall(b"GET / HTTP/1.1\r\nHost: t\r\n\r\n")
                status = common.parse_response(sock.recv(4096))["status"]
        except OSError:
            status = None
    proc.terminate()
    try:
        out, err = proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, err = proc.communicate(timeout=5)
    stderr = err.decode("utf-8", "replace")
    stdout = out.decode("utf-8", "replace")
    warning_lines = [line.strip() for line in (stdout + "\n" + stderr).splitlines()
                     if "Deprecat" in line or "deprecated" in line]
    return {"log_level": log_level, "pythonwarnings": (extra_env or {}).get("PYTHONWARNINGS"),
            "status": status, "stderr_bytes": len(err), "stdout_bytes": len(out),
            "warning_lines": warning_lines, "warning_observed": bool(warning_lines),
            "stderr_first_lines": [line for line in stderr.splitlines() if line.strip()][:8]}


def main() -> None:
    RESULTS.mkdir(exist_ok=True)
    record = {
        "log_error": run_once(log_level="error"),
        "log_info": run_once(log_level="info"),
        "log_info_warnings_default": run_once({"PYTHONWARNINGS": "default"}, log_level="info"),
    }
    (RESULTS / "11_worker_warning.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for name, row in record.items():
        print(name, "observed:", row["warning_observed"], "lines:", row["warning_lines"][:2])
    print("wrote 11_worker_warning.json")


if __name__ == "__main__":
    main()
