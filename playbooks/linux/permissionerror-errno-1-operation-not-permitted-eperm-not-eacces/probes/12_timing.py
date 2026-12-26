"""Time the module calls and the refusing syscalls: 10 cells x 5 sessions x 9 rounds.

    python3 probes/12_timing.py    # writes results/12_timing.json
"""
from __future__ import annotations

import ctypes
import errno as errno_mod
import fcntl
import os
import socket
import struct
import sys
import tempfile
import time

from common import RESULTS, ROOT, save, summarise

SANDBOX = ROOT / "sandbox"
sys.path.insert(0, str(SANDBOX))
import eperm  # noqa: E402

import json  # noqa: E402

HOST = json.loads((RESULTS / "01_host.json").read_text())
STATUS_TEXT = open("/proc/self/status", encoding="utf-8").read()
BND = HOST["status"]["cap_bnd"]
TMP = os.path.join(tempfile.gettempdir(), "eperm94-timing")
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
    ("classify_us", "eperm.from_text()", "−", lambda: eperm.from_text("[Errno 1] Operation not permitted")),
    ("explain_us", "eperm.explain()", "−", lambda: eperm.explain(OSError(1, "Operation not permitted"), "CAP_NET_RAW")),
    ("decode_us", "eperm.decode(CapBnd)", "−", lambda: eperm.decode(BND)),
    ("parse_status_us", "eperm.parse_status(/proc/self/status)", "−", lambda: eperm.parse_status(STATUS_TEXT)),
    ("raw_icmp_us", "socket(AF_INET, SOCK_RAW, IPPROTO_ICMP)", "EPERM", raw_icmp),
    ("icmp_dgram_us", "socket(AF_INET, SOCK_DGRAM, IPPROTO_ICMP)", "EACCES", icmp_dgram),
    ("chown_us", "chown(file, 0, -1)", "EPERM", lambda: os.chown(TMP, 0, -1)),
    ("xattr_trusted_us", "setxattr(file, trusted.t94, 1)", "EPERM", lambda: os.setxattr(TMP, "trusted.t94", b"1")),
    ("kill_pid1_us", "kill(1, 0)", "EPERM", lambda: os.kill(1, 0)),
    ("bind80_us", "bind(127.0.0.1:80)", "EACCES", bind80),
]


def main() -> None:
    sessions = 5
    rounds = 9
    cells: dict[str, dict] = {}
    for key, label, expected, fn in CELLS:
        first_errno = swallow(fn)
        actual = errno_mod.errorcode.get(first_errno) if first_errno is not None else "ok"
        sessions_medians: list[float] = []
        all_values: list[float] = []
        for _session in range(sessions):
            values = []
            for _round in range(rounds):
                start = time.perf_counter_ns()
                swallow(fn)
                values.append((time.perf_counter_ns() - start) / 1000.0)
            all_values.extend(values)
            sessions_medians.append(sum(sorted(values)[len(values) // 2:len(values) // 2 + 1]) / 1.0
                                    if len(values) % 2 else (sorted(values)[len(values) // 2 - 1]
                                                             + sorted(values)[len(values) // 2]) / 2)
        stats = summarise(all_values, 2)
        median = stats["median"]
        cells[key] = {
            "label": label, "expected": expected, "outcome": actual,
            "median_us": median, "min_us": stats["min"], "max_us": stats["max"],
            "session_low_us": round(min(sessions_medians), 2),
            "session_high_us": round(max(sessions_medians), 2),
            "calls_per_s": int(1_000_000 / median) if median > 0 else 0,
            "calls_per_round": 1, "sessions": sessions, "rounds_each": rounds,
        }
        print(f"{key:18s} {actual:5s} median {median:8.2f} µs  min {stats['min']:.2f} "
              f"max {stats['max']:.2f}  session {min(sessions_medians):.2f}-{max(sessions_medians):.2f}")
    payload = {
        "meta": {"cells": len(CELLS), "sessions": sessions, "rounds_each": rounds,
                 "runs_total": len(CELLS) * sessions * rounds},
        "cells": cells,
    }
    save("12_timing.json", payload)


if __name__ == "__main__":
    main()
