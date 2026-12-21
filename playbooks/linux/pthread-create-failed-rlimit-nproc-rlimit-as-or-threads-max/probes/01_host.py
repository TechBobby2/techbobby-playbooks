"""Record the host facts the article quotes: kernel, glibc, Python, and the limits in force.

    python3 probes/01_host.py     # writes results/01_host.json
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import pathlib
import platform
import resource
import subprocess
import sys
import threading
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RESULTS = ROOT / "results"
OUT = RESULTS / "01_host.json"

LIMIT_NAMES = {
    "RLIMIT_NPROC": resource.RLIMIT_NPROC,
    "RLIMIT_NOFILE": resource.RLIMIT_NOFILE,
    "RLIMIT_AS": resource.RLIMIT_AS,
    "RLIMIT_STACK": resource.RLIMIT_STACK,
    "RLIMIT_CORE": resource.RLIMIT_CORE,
    "RLIMIT_DATA": resource.RLIMIT_DATA,
}
SYSCTLS = ("/proc/sys/kernel/threads-max", "/proc/sys/kernel/pid_max",
           "/proc/sys/vm/max_map_count", "/proc/sys/vm/overcommit_memory",
           "/proc/sys/fs/file-max")


def uid_threads(uid: int | None = None) -> int:
    wanted = str(os.getuid() if uid is None else uid)
    total = 0
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        try:
            text = pathlib.Path(f"/proc/{entry}/status").read_text()
        except OSError:
            continue
        real_uid, count = None, 0
        for line in text.splitlines():
            if line.startswith("Uid:"):
                real_uid = line.split()[1]
            elif line.startswith("Threads:"):
                count = int(line.split()[1])
        if real_uid == wanted:
            total += count
    return total


def read(path: str) -> str | None:
    try:
        return pathlib.Path(path).read_text().strip()
    except OSError:
        return None


def main() -> None:
    limits_text = pathlib.Path("/proc/self/limits").read_text()
    libc = ctypes.CDLL(None)
    libc.gnu_get_libc_version.restype = ctypes.c_char_p
    glibc = libc.gnu_get_libc_version().decode()
    uname = os.uname()
    limits = {}
    for name, which in LIMIT_NAMES.items():
        soft, hard = resource.getrlimit(which)
        limits[name] = {"soft": soft, "hard": hard}
    sysconf = {}
    for key in ("SC_THREAD_STACK_MIN", "SC_THREAD_THREADS_MAX", "SC_PAGESIZE",
                "SC_NPROCESSORS_ONLN", "SC_OPEN_MAX"):
        try:
            sysconf[key] = int(os.sysconf(key))
        except (AttributeError, ValueError, OSError):
            sysconf[key] = None
    bash = subprocess.run(["bash", "-c", "ulimit -u; ulimit -s; ulimit -n"], capture_output=True,
                          text=True)
    bash_version = subprocess.run(["bash", "--version"], capture_output=True,
                                  text=True).stdout.splitlines()[0]
    record = {
        "time": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": f"{uname.sysname} {uname.release} {uname.machine}",
        "kernel": uname.release,
        "kernel_version": uname.version,
        "machine": uname.machine,
        "libc": glibc,
        "cpus": os.cpu_count(),
        "affinity": len(os.sched_getaffinity(0)),
        "uid": os.getuid(),
        "uid_threads_idle": uid_threads(),
        "limits": limits,
        "sysconf": sysconf,
        "sysctls": {path: read(path) for path in SYSCTLS},
        "proc_limits_text": limits_text,
        "proc_limits_lines": len(limits_text.splitlines()),
        "proc_limits_sha256": hashlib.sha256(limits_text.encode()).hexdigest(),
        "proc_status_threads": int(read("/proc/self/status").split("Threads:")[1].split()[0])
        if read("/proc/self/status") else None,
        "threading_stack_size_default": threading.stack_size(),
        "bash_version": bash_version,
        "bash_ulimit": bash.stdout.split(),
        "cgroup_v2_present": os.path.exists("/sys/fs/cgroup/pids.max"),
        "cgroup_pids_max": read("/sys/fs/cgroup/pids.max"),
        "cgroup_memory_max": read("/sys/fs/cgroup/memory.max"),
    }
    RESULTS.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({key: record[key] for key in
                      ("python", "platform", "libc", "cpus", "uid_threads_idle", "sysconf",
                       "sysctls", "bash_ulimit")}, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
