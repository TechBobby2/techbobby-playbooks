"""Shared helpers for the MemoryError probes: describe exceptions, summarise numbers, save JSON."""
from __future__ import annotations

import json
import pathlib
import statistics

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
SANDBOX = ROOT / "sandbox"

MIB = 1024 * 1024
GIB = 1024 * MIB


def describe(exc: BaseException, limit: int = 200) -> dict:
    """The parts of an exception a log line would carry."""
    cls = type(exc)
    code = getattr(exc, "errno", None)
    text = " ".join(str(exc).split())
    return {
        "class": cls.__name__,
        "qualname": getattr(cls, "__qualname__", cls.__name__),
        "module": cls.__module__,
        "message": text[:limit],
        "errno": code if isinstance(code, int) else None,
        "is_memory_error": isinstance(exc, MemoryError),
        "is_builtin_class": cls is MemoryError,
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


def vm() -> dict:
    """VmSize, VmRSS and VmData of the current process, in MiB."""
    fields = {}
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith(("VmSize:", "VmRSS:", "VmData:", "VmPeak:")):
                key, value = line.split(":", 1)
                fields[key] = int(value.split()[0]) // 1024
    return {"vmsize_mib": fields.get("VmSize", 0), "vmrss_mib": fields.get("VmRSS", 0),
            "vmdata_mib": fields.get("VmData", 0), "vmpeak_mib": fields.get("VmPeak", 0)}


def run_isolated(fn) -> dict:
    """Run fn() in a forked child and return what it raised ({} on success).

    rlimit and memory changes stay in the child, so one cell cannot move the parent's limits.
    """
    import os
    read_fd, write_fd = os.pipe()
    pid = os.fork()
    if pid == 0:
        os.close(read_fd)
        try:
            result = fn()
            payload = {"ok": True, "result": result if isinstance(result, dict) else {}}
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
                                          "module": "", "qualname": ""}
