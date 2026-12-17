#!/usr/bin/env python3
"""Host facts the rest of the probes depend on: kernel, Python, limits, core pattern, cgroup."""
from __future__ import annotations

import os
import pathlib
import platform
import resource
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import sigprobe  # noqa: E402


def version_of(command: list[str]) -> str:
    done = subprocess.run(command, capture_output=True, text=True, timeout=10)
    lines = (done.stdout + done.stderr).strip().splitlines()
    return lines[0][:140] if lines else ""


def read_text(path: str) -> str:
    try:
        return pathlib.Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def package_version(package: str) -> str:
    dpkg = shutil.which("dpkg-query")
    if not dpkg:
        return ""
    done = subprocess.run([dpkg, "-W", "-f", "${Package} ${Version}", package],
                          capture_output=True, text=True, timeout=10)
    return done.stdout.strip()


def memory_from_vmstat() -> dict:
    out = {}
    for line in read_text("/proc/vmstat").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[0] in ("oom_kill", "pgfault", "pgmajfault"):
            out[parts[0]] = int(parts[1])
    return out


def main() -> None:
    core_soft, core_hard = resource.getrlimit(resource.RLIMIT_CORE)
    as_soft, as_hard = resource.getrlimit(resource.RLIMIT_AS)
    data_soft, data_hard = resource.getrlimit(resource.RLIMIT_DATA)
    meminfo = read_text("/proc/meminfo")
    record = {
        "kernel": platform.release(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "python_impl": platform.python_implementation(),
        "glibc": platform.libc_ver()[1] or "unknown",
        "cpus": os.cpu_count(),
        "page_size": os.sysconf("SC_PAGE_SIZE"),
        "mem_total_bytes": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"),
        "mem_available_kb": int(meminfo.split("MemAvailable:")[1].split()[0])
        if "MemAvailable:" in meminfo else None,
        "shell": os.path.realpath("/bin/sh"),
        "shell_package": package_version("dash"),
        "bash_version": version_of(["bash", "--version"]),
        "timeout_path": shutil.which("timeout"),
        "timeout_version": version_of(["timeout", "--version"]),
        "rlimit_core_soft": core_soft,
        "rlimit_core_hard": core_hard,
        "rlimit_as_soft": as_soft,
        "rlimit_as_hard": as_hard,
        "rlimit_data_soft": data_soft,
        "rlimit_data_hard": data_hard,
        "core_pattern": read_text("/proc/sys/kernel/core_pattern"),
        "core_uses_pid": read_text("/proc/sys/kernel/core_uses_pid"),
        "dmesg_restrict": read_text("/proc/sys/kernel/dmesg_restrict"),
        "dev_kmsg_exists": os.path.exists("/dev/kmsg"),
        "proc_self_cgroup": read_text("/proc/self/cgroup"),
        "sys_fs_cgroup_exists": os.path.exists("/sys/fs/cgroup"),
        "cgroup2_mounted": os.path.exists("/sys/fs/cgroup/cgroup.controllers"),
        "memory_max_readable": os.access("/sys/fs/cgroup/memory.max", os.R_OK),
        "overcommit_memory": read_text("/proc/sys/vm/overcommit_memory"),
        "vmstat": memory_from_vmstat(),
        "uid": os.getuid(),
    }
    dmesg = subprocess.run(["dmesg"], capture_output=True, text=True, timeout=10)
    record["dmesg_exit"] = dmesg.returncode
    record["dmesg_stderr"] = dmesg.stderr.strip()[:120]
    unshare = shutil.which("unshare")
    if unshare:
        attempt = subprocess.run([unshare, "-Ur", "true"], capture_output=True, text=True,
                                 timeout=10)
        record["user_namespace"] = {
            "command": "unshare -Ur true", "returncode": attempt.returncode,
            "stderr": (attempt.stderr or attempt.stdout).strip()[:120]}
    else:
        record["user_namespace"] = {"command": "unshare -Ur true", "returncode": None,
                                    "stderr": "unshare is not on PATH"}
    sigprobe.write("01_host.json", record)
    for key in ("kernel", "python", "glibc", "shell", "shell_package", "timeout_version",
                "rlimit_core_soft", "rlimit_core_hard", "core_pattern", "dmesg_restrict",
                "sys_fs_cgroup_exists", "cgroup2_mounted", "dmesg_exit"):
        print(f"{key}: {record.get(key)}")


if __name__ == "__main__":
    main()
