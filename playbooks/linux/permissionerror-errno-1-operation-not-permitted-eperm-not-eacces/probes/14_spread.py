"""Ten refusing calls x 5 sessions x 5 runs: median, min to max and the session range.

    python3 probes/14_spread.py    # writes results/14_spread.json
"""
from __future__ import annotations

import ctypes
import errno as errno_mod
import fcntl
import os
import socket
import struct
import tempfile
import time

from common import save, summarise

TMP = os.path.join(tempfile.gettempdir(), "eperm94-spread")
with open(TMP, "wb") as handle:
    handle.write(b"eperm94")
LIB = ctypes.CDLL(None, use_errno=True)


def swallow(fn) -> int | None:
    try:
        fn()
        return None
    except OSError as exc:
        return exc.errno


def raw_icmp() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, socket.IPPROTO_ICMP)
    sock.close()


def icmp_dgram() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)
    sock.close()


def bind80() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 80))
    finally:
        sock.close()


def immutable() -> None:
    fd = os.open(TMP, os.O_RDONLY)
    try:
        flags = struct.unpack("i", fcntl.ioctl(fd, 0x80086601, struct.pack("i", 0)))[0]
        fcntl.ioctl(fd, 0x40086602, struct.pack("i", flags | 0x10))
    finally:
        os.close(fd)


def prlimit_raise() -> None:
    old = (ctypes.c_long * 2)()
    LIB.prlimit64(0, ctypes.c_int(7), None, ctypes.byref(old))
    new = (ctypes.c_long * 2)(old[1] + 10, old[1] + 10)
    if LIB.prlimit64(0, ctypes.c_int(7), ctypes.byref(new), None) == -1:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


CELLS = [
    ("raw_icmp_eperm_us", "socket(AF_INET, SOCK_RAW, IPPROTO_ICMP)", raw_icmp, "EPERM"),
    ("sched_fifo_eperm_us", "sched_setscheduler(0, SCHED_FIFO, 1)", lambda: os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(1)), "EPERM"),
    ("chown_eperm_us", "chown(file, 0, -1)", lambda: os.chown(TMP, 0, -1), "EPERM"),
    ("xattr_trusted_eperm_us", "setxattr(file, trusted.t94, 1)", lambda: os.setxattr(TMP, "trusted.t94", b"1"), "EPERM"),
    ("immutable_eperm_us", "ioctl(FS_IOC_SETFLAGS, IMMUTABLE)", immutable, "EPERM"),
    ("prlimit_raise_eperm_us", "prlimit64(0, RLIMIT_NOFILE, hard+10)", prlimit_raise, "EPERM"),
    ("kill_pid1_eperm_us", "kill(1, 0)", lambda: os.kill(1, 0), "EPERM"),
    ("setpriority_pid1_eperm_us", "setpriority(PRIO_PROCESS, 1, 0)", lambda: os.setpriority(os.PRIO_PROCESS, 1, 0), "EPERM"),
    ("bind80_eacces_us", "bind(127.0.0.1:80)", bind80, "EACCES"),
    ("icmp_dgram_eacces_us", "socket(AF_INET, SOCK_DGRAM, IPPROTO_ICMP)", icmp_dgram, "EACCES"),
]


def main() -> None:
    sessions = 5
    runs_each = 5
    cells: dict[str, dict] = {}
    for key, label, fn, expected in CELLS:
        first_errno = swallow(fn)
        actual = errno_mod.errorcode.get(first_errno) if first_errno is not None else "ok"
        all_values: list[float] = []
        session_medians: list[float] = []
        for _session in range(sessions):
            values = []
            for _run in range(runs_each):
                start = time.perf_counter_ns()
                swallow(fn)
                values.append((time.perf_counter_ns() - start) / 1000.0)
            all_values.extend(values)
            ordered = sorted(values)
            session_medians.append(ordered[len(ordered) // 2])
        stats = summarise(all_values, 2)
        cells[key] = {
            "label": label, "expected": expected, "outcome": actual,
            "median": stats["median"], "min": stats["min"], "max": stats["max"],
            "session_low": round(min(session_medians), 2),
            "session_high": round(max(session_medians), 2),
            "runs": runs_each * sessions, "sessions": sessions, "unit": "µs",
        }
        print(f"{key:26s} {actual:5s} median {stats['median']:8.2f} µs  "
              f"{stats['min']:.2f}-{stats['max']:.2f}  session "
              f"{min(session_medians):.2f}-{max(session_medians):.2f}")
    payload = {
        "meta": {"cells": len(CELLS), "sessions": sessions, "runs_each": runs_each,
                 "runs_total": len(CELLS) * sessions * runs_each},
        "cells": cells,
    }
    save("14_spread.json", payload)


if __name__ == "__main__":
    main()
