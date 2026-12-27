"""Shared helpers for the EPERM (errno 1) probes: describe exceptions, summarise timings, fork-isolate calls."""
from __future__ import annotations

import errno as errno_mod
import json
import pathlib
import statistics

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"


def describe(exc: BaseException, limit: int = 160) -> dict:
    """The parts of an exception a log line would carry."""
    code = getattr(exc, "errno", None)
    text = " ".join(str(exc).split())
    return {
        "class": type(exc).__name__,
        "message": text[:limit],
        "errno": code,
        "errno_name": errno_mod.errorcode.get(code) if isinstance(code, int) else None,
        "has_errno": hasattr(exc, "errno"),
    }


def summarise(values: list[float], digits: int = 2) -> dict:
    if not values:
        return {"median": 0.0, "min": 0.0, "max": 0.0, "n": 0}
    return {"median": round(statistics.median(values), digits),
            "min": round(min(values), digits), "max": round(max(values), digits),
            "n": len(values)}


def save(name: str, payload: dict) -> pathlib.Path:
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / name
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return out


def run_isolated(fn) -> dict:
    """Run fn() in a forked child and return what it raised ({} on success).

    The child isolates side effects: nice(), sched_setscheduler(), umask and a changed
    process state stay in the child, and the parent's credentials are untouched.
    """
    import os
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read_fd)
        try:
            fn()
            payload = {"ok": True}
        except BaseException as exc:                                   # noqa: BLE001 - recorded
            payload = {"ok": False, **describe(exc)}
        os.write(write_fd, json.dumps(payload).encode())
        os.close(write_fd)
        os._exit(0)
    os.close(write_fd)
    chunks = []
    while True:
        chunk = os.read(read_fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    os.close(read_fd)
    os.waitpid(pid, 0)
    data = b"".join(chunks).decode()
    return json.loads(data) if data else {"ok": False, "class": "EmptyChild", "message": "",
                                          "errno": None, "errno_name": None}
