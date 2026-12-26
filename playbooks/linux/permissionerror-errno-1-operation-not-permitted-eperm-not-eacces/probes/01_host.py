"""Record the host, the process credentials, the capability sets and the errno facts.

    python3 probes/01_host.py    # writes results/01_host.json
"""
from __future__ import annotations

import ctypes
import errno as errno_mod
import json
import os
import pathlib
import platform
import resource

from common import run_isolated, save

CAPABILITIES = (
    "CAP_CHOWN", "CAP_DAC_OVERRIDE", "CAP_DAC_READ_SEARCH", "CAP_FOWNER", "CAP_FSETID",
    "CAP_KILL", "CAP_SETGID", "CAP_SETUID", "CAP_SETPCAP", "CAP_LINUX_IMMUTABLE",
    "CAP_NET_BIND_SERVICE", "CAP_NET_BROADCAST", "CAP_NET_ADMIN", "CAP_NET_RAW",
    "CAP_IPC_LOCK", "CAP_IPC_OWNER", "CAP_SYS_MODULE", "CAP_SYS_RAWIO", "CAP_SYS_CHROOT",
    "CAP_SYS_PTRACE", "CAP_SYS_PACCT", "CAP_SYS_ADMIN", "CAP_SYS_BOOT", "CAP_SYS_NICE",
    "CAP_SYS_RESOURCE", "CAP_SYS_TIME", "CAP_SYS_TTY_CONFIG", "CAP_MKNOD", "CAP_LEASE",
    "CAP_AUDIT_WRITE", "CAP_AUDIT_CONTROL", "CAP_SETFCAP", "CAP_MAC_OVERRIDE",
    "CAP_MAC_ADMIN", "CAP_SYSLOG", "CAP_WAKE_ALARM", "CAP_BLOCK_SUSPEND", "CAP_AUDIT_READ",
    "CAP_PERFMON", "CAP_BPF", "CAP_CHECKPOINT_RESTORE",
)


def decode(mask_hex: str) -> list[str]:
    value = int(mask_hex or "0", 16)
    return [name for bit, name in enumerate(CAPABILITIES) if value >> bit & 1]


def status_fields() -> dict:
    fields: dict[str, str] = {}
    for line in pathlib.Path("/proc/self/status").read_text().splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


def sysctl(name: str):
    path = pathlib.Path("/proc/sys") / name
    try:
        return path.read_text().strip()
    except OSError:
        return None


def main() -> None:
    uname = os.uname()
    fields = status_fields()
    eff_hex = fields.get("CapEff", "0")
    bnd_hex = fields.get("CapBnd", "0")
    libc_name, libc_version = platform.libc_ver()
    mem_total_kb = 0
    for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            mem_total_kb = int(line.split()[1])
    ppid = os.getppid()
    parent = {}
    for path in (f"/proc/{ppid}/status", "/proc/2/status"):
        try:
            text = pathlib.Path(path).read_text()
        except OSError:
            continue
        for line in text.splitlines():
            if line.startswith(("Name:", "Uid:")):
                key, value = line.split(":", 1)
                parent[key.lower()] = value.strip()
        if parent:
            break

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    libc = ctypes.CDLL(None, use_errno=True)
    ctypes.set_errno(0)
    prlimit_errno = None
    old = (ctypes.c_long * 2)()
    if libc.prlimit64(0, resource.RLIMIT_NOFILE, None, ctypes.byref(old)) == 0:
        new = (ctypes.c_long * 2)(old[1] + 10, old[1] + 10)
        ctypes.set_errno(0)
        if libc.prlimit64(0, resource.RLIMIT_NOFILE, ctypes.byref(new), None) == -1:
            prlimit_errno = ctypes.get_errno()
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (hard + 10, hard + 10))
        setrlimit_result = {"exception": None, "message": ""}
    except Exception as exc:                                           # noqa: BLE001 - recorded
        setrlimit_result = {"exception": type(exc).__name__, "message": str(exc)}

    chmod_root = run_isolated(lambda: os.chmod("/etc/resolv.conf", 0o640))
    kill_pid1 = run_isolated(lambda: os.kill(1, 0))
    kill_parent = run_isolated(lambda: os.kill(ppid, 0))
    kill_missing = run_isolated(lambda: os.kill(999999, 0))

    record = {
        "kernel": uname.release,
        "machine": uname.machine,
        "python": platform.python_version(),
        "glibc": libc_version,
        "cpus": os.cpu_count() or 0,
        "mem_total_kb": mem_total_kb,
        "uid": os.getuid(),
        "gid": os.getgid(),
        "euid": os.geteuid(),
        "pid": os.getpid(),
        "ppid": ppid,
        "parent": parent,
        "pid1_status_exists": os.path.exists("/proc/1/status"),
        "pid1_kill": kill_pid1,
        "parent_kill": kill_parent,
        "missing_kill": kill_missing,
        "chmod_root_resolv": chmod_root,
        "status": {
            "cap_inh": fields.get("CapInh", ""),
            "cap_prm": fields.get("CapPrm", ""),
            "cap_eff": eff_hex,
            "cap_bnd": bnd_hex,
            "cap_amb": fields.get("CapAmb", ""),
            "cap_eff_names": decode(eff_hex),
            "cap_bnd_names": decode(bnd_hex),
            "no_new_privs": fields.get("NoNewPrivs", ""),
            "seccomp": fields.get("Seccomp", ""),
            "seccomp_filters": fields.get("Seccomp_filters", ""),
        },
        "sysctls": {
            "unprivileged_userns_clone": sysctl("kernel/unprivileged_userns_clone"),
            "max_user_namespaces": sysctl("user/max_user_namespaces"),
            "unprivileged_userfaultfd": sysctl("vm/unprivileged_userfaultfd"),
            "perf_event_paranoid": sysctl("kernel/perf_event_paranoid"),
            "ping_group_range": sysctl("net/ipv4/ping_group_range"),
            "ptrace_scope": sysctl("kernel/yama/ptrace_scope"),
            "dmesg_restrict": sysctl("kernel/dmesg_restrict"),
            "unprivileged_bpf_disabled": sysctl("kernel/unprivileged_bpf_disabled"),
            "modules_disabled": sysctl("kernel/modules_disabled"),
        },
        "rlimits": {"nofile_soft": soft, "nofile_hard": hard},
        "errno": {
            "eperm": errno_mod.EPERM,
            "eacces": errno_mod.EACCES,
            "enomem": errno_mod.ENOMEM,
            "enosys": errno_mod.ENOSYS,
            "erofs": errno_mod.EROFS,
            "eperm_name": errno_mod.errorcode[errno_mod.EPERM],
            "eacces_name": errno_mod.errorcode[errno_mod.EACCES],
            "strerror_eperm": os.strerror(errno_mod.EPERM),
            "strerror_eacces": os.strerror(errno_mod.EACCES),
            "eperm_is_eacces": errno_mod.EPERM == errno_mod.EACCES,
        },
        "permission_error_mro": [cls.__name__ for cls in PermissionError.__mro__],
        "permission_error_is_oserror": issubclass(PermissionError, OSError),
        "setrlimit_python": setrlimit_result,
        "setrlimit_prlimit_errno": prlimit_errno,
        "setrlimit_prlimit_name": errno_mod.errorcode.get(prlimit_errno) if prlimit_errno else None,
        "capability_count": len(CAPABILITIES),
    }
    save("01_host.json", record)
    print(json.dumps({key: record[key] for key in
                      ("kernel", "python", "glibc", "uid", "pid", "ppid", "capability_count")},
                     indent=1))
    print("CapEff:", eff_hex, "->", len(record["status"]["cap_eff_names"]), "caps")
    print("CapBnd:", bnd_hex, "->", len(record["status"]["cap_bnd_names"]), "caps")
    print("seccomp:", record["status"]["seccomp"], "filters:", record["status"]["seccomp_filters"],
          "NoNewPrivs:", record["status"]["no_new_privs"])
    print("sysctls:", record["sysctls"])
    print("pid1 kill:", kill_pid1, "| parent kill:", kill_parent, "| missing:", kill_missing)
    print("chmod root resolv:", chmod_root)
    print("setrlimit python:", setrlimit_result, "| prlimit64 errno:",
          record["setrlimit_prlimit_errno"], record["setrlimit_prlimit_name"])


if __name__ == "__main__":
    main()
