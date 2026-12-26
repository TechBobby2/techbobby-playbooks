"""Run every errno cell 5 times in a forked child and record which calls answer EPERM.

    python3 probes/02_cells.py    # writes results/02_cells.json
"""
from __future__ import annotations

import ctypes
import fcntl
import os
import socket
import stat
import struct
import tempfile
import time

from common import run_isolated, save

libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
TMP = os.path.join(tempfile.gettempdir(), "eperm94-cell")
PATH_MODE = TMP + "-mode"
FS_IOC_GETFLAGS = 0x80086601
FS_IOC_SETFLAGS = 0x40086602
FS_IMMUTABLE_FL = 0x00000010
RLIMIT_NOFILE = 7
SYS = {
    "setns": 308, "sethostname": 170, "mount": 165, "bpf": 321, "syslog": 103,
    "acct": 163, "init_module": 175, "delete_module": 176, "process_vm_readv": 310,
    "userfaultfd": 323, "perf_event_open": 298, "add_key": 248, "request_key": 249,
    "keyctl": 250, "io_uring_setup": 425, "clone3": 435, "personality": 135,
    "mbind": 237, "set_mempolicy": 238, "get_mempolicy": 239,
}


def fresh() -> str:
    with open(TMP, "wb") as handle:
        handle.write(b"eperm94")
    return TMP


def check(rc: int) -> None:
    if rc == -1:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def syscall(number: int, *args) -> None:
    ctypes.set_errno(0)
    check(libc.syscall(number, *args))


def c_call(name: str, *args) -> None:
    ctypes.set_errno(0)
    check(getattr(libc, name)(*args))


def socket_raw(proto: int) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_RAW, proto)
    sock.close()


def ptrace(request: int, pid: int) -> None:
    ctypes.set_errno(0)
    libc.ptrace.restype = ctypes.c_long
    check(libc.ptrace(request, pid, 0, 0))


# ------------------------------------------------------------------ capability cells
CALLS = {
    "raw_icmp_socket": lambda: socket_raw(socket.IPPROTO_ICMP),
    "raw_tcp_socket": lambda: socket_raw(socket.IPPROTO_TCP),
    "raw_ip_socket": lambda: socket_raw(socket.IPPROTO_RAW),
    "sched_fifo": lambda: os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(1)),
    "sched_rr": lambda: os.sched_setscheduler(0, os.SCHED_RR, os.sched_param(1)),
    "nice_minus_one": lambda: c_call("nice", -1),
    "chown_uid_root": lambda: os.chown(fresh(), 0, -1),
    "chown_gid_root": lambda: os.chown(fresh(), -1, 0),
    "immutable_flag": lambda: immutable_call(),
    "xattr_trusted": lambda: os.setxattr(fresh(), "trusted.t94", b"1"),
    "unshare_mount_ns": lambda: os.unshare(os.CLONE_NEWNS),
    "setns_net": lambda: setns_call(),
    "sethostname": lambda: c_call("sethostname", ctypes.c_char_p(b"x94"), 2),
    "mount_tmpfs": lambda: syscall(SYS["mount"], ctypes.c_char_p(b"none"),
                                   ctypes.c_char_p(b"/tmp"), ctypes.c_char_p(b"tmpfs"),
                                   ctypes.c_ulong(0), ctypes.c_void_p(0)),
    "clock_settime": lambda: clock_settime_call(),
    "ptrace_pid1": lambda: ptrace(16, 1),
    "mknod_char": lambda: os.mknod(fresh() + "-dev", 0o600 | stat.S_IFCHR, os.makedev(1, 3)),
    "chroot_root": lambda: os.chroot("/"),
    "prlimit_raise": lambda: prlimit_call(raise_hard=True),
    "bpf_map_create": lambda: bpf_map_call(),
    "klogctl_read_all": lambda: klogctl_call(),
    "acct_on": lambda: syscall(SYS["acct"], ctypes.c_char_p(b"/tmp/acct94")),
    "init_module": lambda: syscall(SYS["init_module"], ctypes.c_char_p(b""),
                                   ctypes.c_ulong(0), ctypes.c_char_p(b"")),
    "delete_module": lambda: syscall(SYS["delete_module"], ctypes.c_char_p(b"nope"),
                                     ctypes.c_ulong(0)),
    # ------------------------------------------------------------------ contrast cells
    "icmp_dgram": lambda: (lambda s: (s.close()))(
        socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP)),
    "sched_other": lambda: os.sched_setscheduler(0, os.SCHED_OTHER, os.sched_param(0)),
    "setpriority_neg5": lambda: os.setpriority(os.PRIO_PROCESS, 0, -5),
    "chown_self": lambda: os.chown(fresh(), os.getuid(), os.getgid()),
    "kill_pid1": lambda: os.kill(1, 0),
    "kill_parent": lambda: os.kill(os.getppid(), 0),
    "setpriority_pid1": lambda: os.setpriority(os.PRIO_PROCESS, 1, 0),
    "setpriority_parent": lambda: os.setpriority(os.PRIO_PROCESS, os.getppid(), 0),
    "prlimit_lower": lambda: prlimit_call(raise_hard=False),
    "xattr_user": lambda: os.setxattr(fresh(), "user.t94", b"1"),
    "bind_port_80": lambda: bind_call(80),
    "bind_ephemeral": lambda: bind_call(0),
    "open_mode_0644": lambda: open_with_mode(0o644),
    "open_mode_0000": lambda: open_with_mode(0o000),
    # ------------------------------------------------------------------ seccomp cells
    "ptrace_traceme": lambda: ptrace(0, 0),
    "process_vm_readv_self": lambda: process_vm_readv_call(),
    "unshare_userns": lambda: os.unshare(os.CLONE_NEWUSER),
    "userfaultfd": lambda: syscall(SYS["userfaultfd"], ctypes.c_ulong(0)),
    "perf_event_open": lambda: perf_event_call(),
    "add_key": lambda: syscall(SYS["add_key"], ctypes.c_char_p(b"user"),
                               ctypes.c_char_p(b"k94"), ctypes.c_char_p(b"v"),
                               ctypes.c_size_t(1), ctypes.c_long(-1)),
    "keyctl": lambda: syscall(SYS["keyctl"], ctypes.c_ulong(0)),
    "request_key": lambda: syscall(SYS["request_key"], ctypes.c_char_p(b"user"),
                                   ctypes.c_char_p(b"k94"), ctypes.c_char_p(b""),
                                   ctypes.c_long(-1)),
    "io_uring_setup": lambda: syscall(SYS["io_uring_setup"], ctypes.c_uint(1),
                                      ctypes.create_string_buffer(120)),
    "clone3": lambda: syscall(SYS["clone3"], ctypes.c_void_p(0), ctypes.c_size_t(0)),
    "personality_noaddr": lambda: syscall(SYS["personality"], ctypes.c_ulong(0x0040000)),
    "mbind": lambda: syscall(SYS["mbind"], ctypes.c_ulong(0), ctypes.c_ulong(0),
                             ctypes.c_ulong(0), ctypes.c_ulong(0), ctypes.c_ulong(0),
                             ctypes.c_uint(0)),
    "set_mempolicy": lambda: syscall(SYS["set_mempolicy"], ctypes.c_int(0),
                                     ctypes.c_ulong(0), ctypes.c_ulong(0)),
    "get_mempolicy": lambda: syscall(SYS["get_mempolicy"], ctypes.c_void_p(0),
                                     ctypes.c_void_p(0), ctypes.c_ulong(0),
                                     ctypes.c_ulong(0), ctypes.c_ulong(0)),
}


def open_with_mode(mode: int) -> None:
    """Create a file of our own with this mode, try to open it for reading, then clean up."""
    with open(PATH_MODE, "wb") as handle:
        handle.write(b"eperm94")
    os.chmod(PATH_MODE, mode)
    try:
        fd = os.open(PATH_MODE, os.O_RDONLY)
        os.close(fd)
    finally:
        os.chmod(PATH_MODE, 0o600)
        os.unlink(PATH_MODE)


def immutable_call() -> None:
    path = fresh()
    fd = os.open(path, os.O_RDONLY)
    try:
        flags = struct.unpack("i", fcntl.ioctl(fd, FS_IOC_GETFLAGS, struct.pack("i", 0)))[0]
        fcntl.ioctl(fd, FS_IOC_SETFLAGS, struct.pack("i", flags | FS_IMMUTABLE_FL))
    finally:
        os.close(fd)


def setns_call() -> None:
    fd = os.open("/proc/self/ns/net", os.O_RDONLY)
    try:
        syscall(SYS["setns"], ctypes.c_int(fd), ctypes.c_int(0x40000000))
    finally:
        os.close(fd)


def clock_settime_call() -> None:
    ts = (ctypes.c_long * 2)(0, 0)
    ctypes.set_errno(0)
    check(libc.clock_settime(0, ctypes.byref(ts)))


def prlimit_call(raise_hard: bool) -> None:
    old = (ctypes.c_long * 2)()
    ctypes.set_errno(0)
    check(libc.prlimit64(0, ctypes.c_int(RLIMIT_NOFILE), None, ctypes.byref(old)))
    if raise_hard:
        new = (ctypes.c_long * 2)(old[1] + 10, old[1] + 10)
    else:
        new = (ctypes.c_long * 2)(min(old[0], 512), old[1])
    ctypes.set_errno(0)
    check(libc.prlimit64(0, ctypes.c_int(RLIMIT_NOFILE), ctypes.byref(new), None))


def bpf_map_call() -> None:
    attr = (ctypes.c_uint32 * 4)(1, 4, 8, 1)   # HASH, key 4, value 8, max_entries 1
    syscall(SYS["bpf"], ctypes.c_int(0), ctypes.byref(attr), ctypes.c_uint(ctypes.sizeof(attr)))


def klogctl_call() -> None:
    buf = ctypes.create_string_buffer(16)
    syscall(SYS["syslog"], ctypes.c_int(3), buf, ctypes.c_int(16))


def bind_call(port: int) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", port))
    finally:
        sock.close()


def process_vm_readv_call() -> None:
    buf = ctypes.create_string_buffer(16)
    local = (ctypes.c_long * 2)(ctypes.addressof(buf), 16)
    remote = (ctypes.c_long * 2)(ctypes.addressof(buf), 16)
    syscall(SYS["process_vm_readv"], ctypes.c_int(os.getpid()), ctypes.byref(local),
            ctypes.c_ulong(1), ctypes.byref(remote), ctypes.c_ulong(1), ctypes.c_ulong(0))


def perf_event_call() -> None:
    attr = ctypes.create_string_buffer(128)
    syscall(SYS["perf_event_open"], attr, ctypes.c_int(0), ctypes.c_int(-1),
            ctypes.c_int(-1), ctypes.c_ulong(0))


# id, label, group, syscall, capability, gate
# Gate labels: capability (the named capability alone); capability-or-filter (the named
# capability, and the call is also on the seccomp filter's list); filter (no capability named;
# the filter refused it); sysctl-or-filter (a sysctl value of 0 refuses it and the filter could
# also refuse it); filter-or-sysctl (perf_event_open: perf_event_paranoid and common container
# filter lists); filter-or-policy (unshare(CLONE_NEWUSER): max_user_namespaces would answer
# ENOSPC, so the measured EPERM came from a filter or another policy); capability-or-sysctl
# (the named capability, and a sysctl value of 1 refuses the call on its own: bpf with
# unprivileged_bpf_disabled = 1, klogctl READ_ALL with dmesg_restrict = 1, init_module and
# delete_module with modules_disabled = 1); filter-enosys;
# uid; eacces; mode-bits (EACCES from the mode bits of a file of our own); ok.
CELLS = [
    ("raw_icmp_socket", "socket(AF_INET, SOCK_RAW, IPPROTO_ICMP)", "capability", "socket", "CAP_NET_RAW", "capability"),
    ("raw_tcp_socket", "socket(AF_INET, SOCK_RAW, IPPROTO_TCP)", "capability", "socket", "CAP_NET_RAW", "capability"),
    ("raw_ip_socket", "socket(AF_INET, SOCK_RAW, IPPROTO_RAW)", "capability", "socket", "CAP_NET_RAW", "capability"),
    ("sched_fifo", "sched_setscheduler(0, SCHED_FIFO, 1)", "capability", "sched_setscheduler", "CAP_SYS_NICE", "capability"),
    ("sched_rr", "sched_setscheduler(0, SCHED_RR, 1)", "capability", "sched_setscheduler", "CAP_SYS_NICE", "capability"),
    ("nice_minus_one", "nice(-1)", "capability", "nice", "CAP_SYS_NICE", "capability"),
    ("chown_uid_root", "chown(file, 0, -1)", "capability", "chown", "CAP_CHOWN", "capability"),
    ("chown_gid_root", "chown(file, -1, 0)", "capability", "chown", "CAP_CHOWN", "capability"),
    ("immutable_flag", "ioctl(FS_IOC_SETFLAGS, flags | FS_IMMUTABLE_FL)", "capability", "ioctl", "CAP_LINUX_IMMUTABLE", "capability"),
    ("xattr_trusted", "setxattr(file, trusted.t94, 1)", "capability", "setxattr", "CAP_SYS_ADMIN", "capability"),
    ("unshare_mount_ns", "unshare(CLONE_NEWNS)", "capability", "unshare", "CAP_SYS_ADMIN", "capability"),
    ("setns_net", "setns(netns, CLONE_NEWNET)", "capability", "setns", "CAP_SYS_ADMIN", "capability"),
    ("sethostname", "sethostname(x94, 2)", "capability", "sethostname", "CAP_SYS_ADMIN", "capability"),
    ("mount_tmpfs", "mount(none, /tmp, tmpfs, 0)", "capability", "mount", "CAP_SYS_ADMIN", "capability"),
    ("clock_settime", "clock_settime(CLOCK_REALTIME, 0)", "capability", "clock_settime", "CAP_SYS_TIME", "capability"),
    ("ptrace_pid1", "ptrace(PTRACE_ATTACH, 1, 0, 0)", "capability", "ptrace", "CAP_SYS_PTRACE", "capability-or-filter"),
    ("mknod_char", "mknod(char device 1:3)", "capability", "mknod", "CAP_MKNOD", "capability"),
    ("chroot_root", "chroot(/)", "capability", "chroot", "CAP_SYS_CHROOT", "capability"),
    ("prlimit_raise", "prlimit64(0, RLIMIT_NOFILE, hard+10)", "capability", "prlimit64", "CAP_SYS_RESOURCE", "capability"),
    ("bpf_map_create", "bpf(BPF_MAP_CREATE, HASH 4/8/1)", "capability", "bpf", "CAP_BPF", "capability-or-sysctl"),
    ("klogctl_read_all", "klogctl(SYSLOG_ACTION_READ_ALL, 16)", "capability", "syslog", "CAP_SYSLOG", "capability-or-sysctl"),
    ("acct_on", "acct(/tmp/acct94)", "capability", "acct", "CAP_SYS_PACCT", "capability"),
    ("init_module", "init_module(empty, 0)", "capability", "init_module", "CAP_SYS_MODULE", "capability-or-sysctl"),
    ("delete_module", "delete_module(nope, 0)", "capability", "delete_module", "CAP_SYS_MODULE", "capability-or-sysctl"),
    ("icmp_dgram", "socket(AF_INET, SOCK_DGRAM, IPPROTO_ICMP)", "contrast", "socket", None, "eacces"),
    ("sched_other", "sched_setscheduler(0, SCHED_OTHER, 0)", "contrast", "sched_setscheduler", None, "ok"),
    ("setpriority_neg5", "setpriority(PRIO_PROCESS, 0, -5)", "contrast", "setpriority", None, "eacces"),
    ("chown_self", "chown(file, uid, gid)", "contrast", "chown", None, "ok"),
    ("kill_pid1", "kill(1, 0)", "contrast", "kill", None, "uid"),
    ("kill_parent", "kill(ppid, 0)", "contrast", "kill", None, "ok"),
    ("setpriority_pid1", "setpriority(PRIO_PROCESS, 1, 0)", "contrast", "setpriority", None, "uid"),
    ("setpriority_parent", "setpriority(PRIO_PROCESS, ppid, 0)", "contrast", "setpriority", None, "ok"),
    ("prlimit_lower", "prlimit64(0, RLIMIT_NOFILE, 512, hard)", "contrast", "prlimit64", None, "ok"),
    ("xattr_user", "setxattr(file, user.t94, 1)", "contrast", "setxattr", None, "ok"),
    ("bind_port_80", "bind(127.0.0.1:80)", "contrast", "bind", None, "eacces"),
    ("bind_ephemeral", "bind(127.0.0.1:0)", "contrast", "bind", None, "ok"),
    ("open_mode_0644", "open(file mode 0644, O_RDONLY)", "contrast", "openat", None, "ok"),
    ("open_mode_0000", "open(file mode 0000, O_RDONLY)", "contrast", "openat", None, "mode-bits"),
    ("ptrace_traceme", "ptrace(PTRACE_TRACEME, 0, 0, 0)", "seccomp", "ptrace", None, "filter"),
    ("process_vm_readv_self", "process_vm_readv(getpid(), 16, 16, 0)", "seccomp", "process_vm_readv", None, "filter"),
    ("unshare_userns", "unshare(CLONE_NEWUSER)", "seccomp", "unshare", None, "filter-or-policy"),
    ("userfaultfd", "userfaultfd(0)", "seccomp", "userfaultfd", None, "sysctl-or-filter"),
    ("perf_event_open", "perf_event_open(zero attr, self, -1, -1, 0)", "seccomp", "perf_event_open", None, "filter-or-sysctl"),
    ("add_key", "add_key(user, k94, v, 1, -1)", "seccomp", "add_key", None, "filter-enosys"),
    ("keyctl", "keyctl(0)", "seccomp", "keyctl", None, "filter-enosys"),
    ("request_key", "request_key(user, k94, , -1)", "seccomp", "request_key", None, "filter-enosys"),
    ("io_uring_setup", "io_uring_setup(1, 120 bytes)", "seccomp", "io_uring_setup", None, "filter-enosys"),
    ("clone3", "clone3(NULL, 0)", "seccomp", "clone3", None, "filter-enosys"),
    ("personality_noaddr", "personality(ADDR_NO_RANDOMIZE)", "seccomp", "personality", None, "ok"),
    ("mbind", "mbind(0, 0, 0, 0, 0, 0)", "seccomp", "mbind", None, "ok"),
    ("set_mempolicy", "set_mempolicy(0, 0, 0)", "seccomp", "set_mempolicy", None, "ok"),
    ("get_mempolicy", "get_mempolicy(NULL, NULL, 0, 0, 0)", "seccomp", "get_mempolicy", None, "ok"),
]

PAIRS = [
    ("raw socket type", "raw_icmp_socket", "icmp_dgram"),
    ("scheduler policy", "sched_fifo", "sched_other"),
    ("lowering nice", "nice_minus_one", "setpriority_neg5"),
    ("file owner", "chown_uid_root", "chown_self"),
    ("target process", "kill_pid1", "kill_parent"),
    ("priority target", "setpriority_pid1", "setpriority_parent"),
    ("hard limit", "prlimit_raise", "prlimit_lower"),
    ("xattr namespace", "xattr_trusted", "xattr_user"),
    ("bound port", "bind_ephemeral", "bind_port_80"),
    ("file mode bits", "open_mode_0644", "open_mode_0000"),
]


def main() -> None:
    runs_each = 5
    cells = {}
    for cell_id, label, group, syscall_name, capability, gate in CELLS:
        fn = CALLS[cell_id]
        results = [run_isolated(fn) for _ in range(runs_each)]
        signatures = []
        for row in results:
            if row.get("ok"):
                signatures.append("OK")
            else:
                signatures.append(f"{row.get('errno')}:{row.get('class')}:{row.get('message')}")
        first = results[0]
        ok_runs = sum(1 for row in results if row.get("ok"))
        record = {
            "label": label, "group": group, "syscall": syscall_name,
            "capability": capability, "gate": gate,
            "runs": runs_each, "ok_runs": ok_runs,
            "identical_runs": len(set(signatures)) == 1 and runs_each or
            max(signatures.count(sig) for sig in set(signatures)),
            "ok": ok_runs == runs_each,
            "errno": None if first.get("ok") else first.get("errno"),
            "errno_name": None if first.get("ok") else first.get("errno_name"),
            "class": None if first.get("ok") else first.get("class"),
            "message": None if first.get("ok") else first.get("message"),
            "result": "ok" if first.get("ok") else (first.get("errno_name") or str(first.get("errno"))),
        }
        cells[cell_id] = record
        print(f"{cell_id:24s} {record['result']:6s} gate={gate:18s} identical={record['identical_runs']}/{runs_each}")

    groups = {"capability": 0, "contrast": 0, "seccomp": 0}
    outcomes: dict[str, int] = {}
    for record in cells.values():
        groups[record["group"]] += 1
        outcomes[record["result"]] = outcomes.get(record["result"], 0) + 1
    payload = {
        "meta": {
            "cells": len(cells), "runs_each": runs_each, "calls": len(cells) * runs_each,
            "groups": groups, "outcomes": outcomes,
            "all_identical": all(r["identical_runs"] == runs_each for r in cells.values()),
            "pairs": len(PAIRS),
        },
        "pairs": [{"pair": name, "a": a, "b": b} for name, a, b in PAIRS],
        "cells": cells,
        "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    save("02_cells.json", payload)
    print("cells:", len(cells), "groups:", groups, "outcomes:", outcomes,
          "all identical:", payload["meta"]["all_identical"])


if __name__ == "__main__":
    main()
