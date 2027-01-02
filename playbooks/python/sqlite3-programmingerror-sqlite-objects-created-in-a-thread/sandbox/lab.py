"""Shared helpers for the probes: fresh databases, thread-id masking, child runs."""
from __future__ import annotations

import os
import pathlib
import re
import sqlite3
import subprocess
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent

ID_PAIR = re.compile(r"created in thread id \d+ and this is thread id \d+")


def mask_ids(message: str) -> str:
    return ID_PAIR.sub("created in thread id <created> and this is thread id <this>", message)


def fresh_db(seed_rows: int = 0) -> str:
    directory = tempfile.mkdtemp(prefix="threadsafe-")
    path = os.path.join(directory, "app.db")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE items(id INTEGER PRIMARY KEY, name TEXT)")
    if seed_rows:
        conn.executemany("INSERT INTO items(name) VALUES (?)",
                         [(f"s{i}",) for i in range(seed_rows)])
    conn.commit()
    conn.close()
    return path


def run_driver(script: str, *args: str, timeout: int = 120) -> dict:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": os.environ.get("HOME", "/tmp"),
           "PYTHONDONTWRITEBYTECODE": "1", "TZ": "UTC"}
    done = subprocess.run([sys.executable, str(HERE / script), *args], capture_output=True,
                          text=True, timeout=timeout, env=env, cwd=str(HERE))
    if done.returncode != 0:
        raise RuntimeError(f"{script} {args}: exit {done.returncode}\n{done.stderr[-500:]}")
    return _last_json(done.stdout)


def _last_json(stdout: str) -> dict:
    import json
    lines = [line for line in stdout.strip().splitlines() if line.strip()]
    return json.loads(lines[-1])
