"""Decode the capability sets and tie each measured cell to its capability bit.

    python3 probes/03_caps.py    # reads 01_host.json + 02_cells.json -> results/03_caps.json
"""
from __future__ import annotations

import json

from common import RESULTS, save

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

# Capability, what the documentation says it gates, and the measured cell(s) that name it.
REFERENCED = [
    ("CAP_CHOWN", "chown(2): change file owner or group", "chown_uid_root, chown_gid_root"),
    ("CAP_FOWNER", "chmod(2): change a mode bit of a file you do not own", "chmod_nonowner (root-owned 0444 file on the writable root tmpfs: EPERM 1)"),
    ("CAP_KILL", "kill(2): signal another uid's process", "kill_pid1 (uid mismatch also answered EPERM)"),
    ("CAP_LINUX_IMMUTABLE", "FS_IOC_SETFLAGS: set FS_IMMUTABLE_FL or FS_APPEND_FL", "immutable_flag"),
    ("CAP_NET_BIND_SERVICE", "bind(2): bind a port below 1,024", "bind_port_80 (answered EACCES, not EPERM)"),
    ("CAP_NET_RAW", "socket(2): open a SOCK_RAW socket", "raw_icmp_socket, raw_tcp_socket, raw_ip_socket"),
    ("CAP_SYS_MODULE", "init_module(2)/delete_module(2) while modules_disabled = 0", "init_module, delete_module (modules_disabled = 1 refuses them even with CAP_SYS_MODULE)"),
    ("CAP_SYS_CHROOT", "chroot(2)", "chroot_root"),
    ("CAP_SYS_PTRACE", "ptrace(2): trace a process", "ptrace_pid1 (also blocked by the filter)"),
    ("CAP_SYS_PACCT", "acct(2)", "acct_on"),
    ("CAP_SYS_ADMIN", "mount(2), setns(2), sethostname(2), trusted.* xattrs", "mount_tmpfs, setns_net, sethostname, xattr_trusted, unshare_mount_ns"),
    ("CAP_SYS_NICE", "nice(2), sched_setscheduler(2): raise priority", "sched_fifo, sched_rr, nice_minus_one"),
    ("CAP_SYS_RESOURCE", "prlimit(2): raise a hard limit", "prlimit_raise"),
    ("CAP_SYS_TIME", "clock_settime(2), settimeofday(2)", "clock_settime"),
    ("CAP_MKNOD", "mknod(2): create a device node", "mknod_char"),
    ("CAP_SYSLOG", "syslog(2): read the kernel ring buffer while dmesg_restrict = 1", "klogctl_read_all (CAP_SYSLOG or dmesg_restrict = 0)"),
    ("CAP_BPF", "bpf(2): privileged BPF map and program commands", "bpf_map_create (refused while unprivileged_bpf_disabled = 1 when CAP_BPF is absent)"),
]


def main() -> None:
    host = json.loads((RESULTS / "01_host.json").read_text())
    cells = json.loads((RESULTS / "02_cells.json").read_text())["cells"]
    eff = int(host["status"]["cap_eff"], 16)
    bnd = int(host["status"]["cap_bnd"], 16)
    rows = []
    for name, gate_doc, cell_names in REFERENCED:
        bit = CAPABILITIES.index(name)
        rows.append({
            "capability": name, "bit": bit, "in_bounding": bool(bnd >> bit & 1),
            "in_effective": bool(eff >> bit & 1), "doc": gate_doc, "cells": cell_names,
        })
    payload = {
        "capability_count": len(CAPABILITIES),
        "cap_eff_hex": host["status"]["cap_eff"],
        "cap_bnd_hex": host["status"]["cap_bnd"],
        "cap_eff_count": len(host["status"]["cap_eff_names"]),
        "cap_bnd_count": len(host["status"]["cap_bnd_names"]),
        "cap_bnd_popcount": bnd.bit_count(),
        "cap_eff_popcount": eff.bit_count(),
        "highest_bounding_bit": bnd.bit_length() - 1,
        "referenced_capabilities": len(rows),
        "referenced_in_bounding": sum(1 for row in rows if row["in_bounding"]),
        "referenced_in_effective": sum(1 for row in rows if row["in_effective"]),
        "cells_with_capability": sum(1 for cell in cells.values() if cell.get("capability")),
        "seccomp": host["status"]["seccomp"],
        "seccomp_filters": host["status"]["seccomp_filters"],
        "no_new_privs": host["status"]["no_new_privs"],
        "rows": rows,
    }
    save("03_caps.json", payload)
    print(f"CapBnd {host['status']['cap_bnd']} popcount {payload['cap_bnd_popcount']}, "
          f"CapEff {host['status']['cap_eff']} popcount {payload['cap_eff_popcount']}")
    print(f"referenced capabilities: {len(rows)}, in bounding {payload['referenced_in_bounding']}, "
          f"in effective {payload['referenced_in_effective']}")
    for row in rows:
        print(f"  {row['capability']:22s} bit {row['bit']:2d} bnd={row['in_bounding']} eff={row['in_effective']}")


if __name__ == "__main__":
    main()
