"""Verify every quotation against the saved pages and Linux 6.12 source lines.

    python3 probes/06_sources.py    # reads sources/ -> results/06_sources.json
"""
from __future__ import annotations

import json
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCES = ROOT / "sources"
OUT = ROOT / "results" / "06_sources.json"


def norm(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = " ".join(text.split())
    text = re.sub(r"\s+\(\)", "()", text)
    text = re.sub(r"\(\)\s+([,.;:])", r"()\1", text)
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    text = re.sub(r"\s+\)", ")", text)
    return text


DOC_QUOTES = [
    {"key": "doc_caps_intro", "file": "caps7.txt", "page": "capabilities(7) — Capabilities",
     "must": "Starting with Linux 2.2, Linux divides the privileges traditionally associated "
             "with superuser into distinct units, known as capabilities, which can be "
             "independently enabled and disabled. Capabilities are a per-thread attribute."},
    {"key": "doc_caps_nice", "file": "caps7.txt", "page": "capabilities(7) — CAP_SYS_NICE",
     "must": "Lower the process nice value ( nice(2), setpriority(2)) and change the nice "
             "value for arbitrary processes; • set real-time scheduling policies for calling "
             "process, and set scheduling policies and priorities for arbitrary processes "
             "( sched_setscheduler(2), sched_setparam(2), sched_setattr(2));"},
    {"key": "doc_raw_cap", "file": "raw7.txt", "page": "raw(7) — Raw IPv4/IPv6 sockets",
     "must": "In order to create a raw socket, a process must have the CAP_NET_RAW capability "
             "in the user namespace that governs its network namespace."},
    {"key": "doc_chmod_eperm", "file": "chmod2.txt", "page": "chmod(2) — ERRORS",
     "must": "EPERM The effective UID does not match the owner of the file, and the process is "
             "not privileged (Linux: it does not have the CAP_FOWNER capability)."},
    {"key": "doc_chown_cap", "file": "chown2.txt", "page": "chown(2) — DESCRIPTION",
     "must": "Only a privileged process (Linux: one with the CAP_CHOWN capability) may change "
             "the owner of a file."},
    {"key": "doc_kill_uid", "file": "kill2.txt", "page": "kill(2) — DESCRIPTION",
     "must": "For a process to have permission to send a signal, it must either be privileged "
             "(under Linux: have the CAP_KILL capability in the user namespace of the target "
             "process), or the real or effective user ID of the sending process must equal the "
             "real or saved set- user-ID of the target process."},
    {"key": "doc_prlimit_eperm", "file": "prlimit2.txt", "page": "prlimit(2) — ERRORS",
     "must": "EPERM An unprivileged process tried to raise the hard limit; the CAP_SYS_RESOURCE "
             "capability is required to do this."},
    {"key": "doc_ptrace_eperm", "file": "ptrace2.txt", "page": "ptrace(2) — ERRORS",
     "must": "EPERM The specified process cannot be traced. This could be because the tracer "
             "has insufficient privileges (the required capability is CAP_SYS_PTRACE ); "
             "unprivileged processes cannot trace processes that they cannot send signals to "
             "or those running set-user-ID/set-group-ID programs, for obvious reasons."},
    {"key": "doc_seccomp_errno", "file": "seccomp2.txt",
     "page": "seccomp(2) — Return values",
     "must": "SECCOMP_RET_ERRNO This value results in the SECCOMP_RET_DATA portion of the "
             "filter's return value being passed to user space as the errno value without "
             "executing the system call."},
    {"key": "doc_docker_seccomp", "file": "docker_seccomp.txt",
     "page": "Docker Docs — Seccomp security profiles",
     "must": "Docker's default seccomp profile is an allowlist which specifies the calls that "
             "are allowed."},
    {"key": "doc_xattr_trusted", "file": "xattr7.txt", "page": "xattr(7) — Trusted extended attributes",
     "must": "Trusted extended attributes are visible and accessible only to processes that "
             "have the CAP_SYS_ADMIN capability."},
    {"key": "doc_mknod_eperm", "file": "mknod2.txt", "page": "mknod(2) — ERRORS",
     "must": "EPERM mode requested creation of something other than a regular file, FIFO "
             "(named pipe), or UNIX domain socket, and the caller is not privileged (Linux: "
             "does not have the CAP_MKNOD capability); also returned if the filesystem "
             "containing path does not support the type of node requested."},
    {"key": "doc_sethostname_eperm", "file": "sethostname2.txt", "page": "sethostname(2) — ERRORS",
     "must": "EPERM For sethostname (), the caller did not have the CAP_SYS_ADMIN capability "
             "in the user namespace associated with its UTS namespace (see namespaces(7) )."},
    {"key": "doc_unshare_eperm", "file": "unshare2.txt", "page": "unshare(2) — ERRORS",
     "must": "EPERM The calling process did not have the required privileges for this "
             "operation."},
    {"key": "doc_clock_eperm", "file": "clock_settime2.txt", "page": "clock_settime(2) — ERRORS",
     "must": "EPERM clock_settime () does not have permission to set the clock indicated."},
    {"key": "doc_open_eacces", "file": "open2.txt", "page": "open(2) — ERRORS",
     "must": "EACCES The requested access to the file is not allowed, or search permission is "
             "denied for one of the directories in the path prefix of path, or the file did not "
             "exist yet and write access to the parent directory is not allowed. (See also "
             "path_resolution(7).)"},
    {"key": "doc_unshare_enospc", "file": "unshare2.txt", "page": "unshare(2) — ERRORS",
     "must": "ENOSPC (since Linux 4.9) One of the values in flags specified the creation of a new "
             "user namespace, but doing so would have caused the limit defined by the "
             "corresponding file in /proc/sys/user to be exceeded. For further details, see "
             "namespaces(7)."},
]

SOURCE_QUOTES = [
    {"key": "src_cap_capable", "file": "src/security_commoncap.c", "start": 67, "end": 79,
     "page": "Linux 6.12, security/commoncap.c, cap_capable()",
     "must": "return cap_raised(cred->cap_effective, cap) ? 0 : -EPERM;"},
    {"key": "src_settime", "file": "src/security_commoncap.c", "start": 113, "end": 118,
     "page": "Linux 6.12, security/commoncap.c, cap_settime()",
     "must": "if (!capable(CAP_SYS_TIME))"},
    {"key": "src_raw_socket", "file": "src/net_ipv4_af_inet.c", "start": 313, "end": 316,
     "page": "Linux 6.12, net/ipv4/af_inet.c, inet_create()",
     "must": "sock->type == SOCK_RAW && !kern"},
    {"key": "src_setpriority", "file": "src/kernel_sys.c", "start": 203, "end": 214,
     "page": "Linux 6.12, kernel/sys.c, set_one_prio()",
     "must": "error = -EACCES;"},
    {"key": "src_chown_ok", "file": "src/fs_attr.c", "start": 94, "end": 107,
     "page": "Linux 6.12, fs/attr.c, chown_ok()",
     "must": "capable_wrt_inode_uidgid(idmap, inode, CAP_CHOWN)"},
    {"key": "src_setattr_prepare", "file": "src/fs_attr.c", "start": 181, "end": 196,
     "page": "Linux 6.12, fs/attr.c, setattr_prepare()",
     "must": "if (!inode_owner_or_capable(idmap, inode))"},
    {"key": "src_immutable", "file": "src/fs_ioctl.c", "start": 592, "end": 597,
     "page": "Linux 6.12, fs/ioctl.c, fileattr_set_prepare()",
     "must": "!capable(CAP_LINUX_IMMUTABLE)"},
    {"key": "src_xattr_trusted", "file": "src/fs_xattr.c", "start": 132, "end": 139,
     "page": "Linux 6.12, fs/xattr.c, xattr_permission()",
     "must": "if (!capable(CAP_SYS_ADMIN))"},
    {"key": "src_sethostname", "file": "src/kernel_sys.c", "start": 1384, "end": 1392,
     "page": "Linux 6.12, kernel/sys.c, __do_sys_sethostname()",
     "must": "ns_capable(current->nsproxy->uts_ns->user_ns, CAP_SYS_ADMIN)"},
    {"key": "src_prlimit", "file": "src/kernel_sys.c", "start": 1485, "end": 1495,
     "page": "Linux 6.12, kernel/sys.c, do_prlimit()",
     "must": "new_rlim->rlim_max > rlim->rlim_max"},
    {"key": "src_kill_permission", "file": "src/kernel_signal.c", "start": 846, "end": 861,
     "page": "Linux 6.12, kernel/signal.c, check_kill_permission()",
     "must": "!kill_ok_by_cred(t)"},
    {"key": "src_ptrace_cap", "file": "src/kernel_ptrace.c", "start": 268, "end": 273,
     "page": "Linux 6.12, kernel/ptrace.c, ptrace_has_cap()",
     "must": "ns_capable(ns, CAP_SYS_PTRACE)"},
    {"key": "src_unshare_ns", "file": "src/kernel_nsproxy.c", "start": 221, "end": 226,
     "page": "Linux 6.12, kernel/nsproxy.c, unshare_nsproxy_namespaces()",
     "must": "if (!ns_capable(user_ns, CAP_SYS_ADMIN))"},
    {"key": "src_mount", "file": "src/fs_namespace.c", "start": 1974, "end": 1977,
     "page": "Linux 6.12, fs/namespace.c, may_mount()",
     "must": "ns_capable(current->nsproxy->mnt_ns->user_ns, CAP_SYS_ADMIN)"},
    {"key": "src_module", "file": "src/kernel_module_main.c", "start": 2644, "end": 2650,
     "page": "Linux 6.12, kernel/module/main.c, may_init_module()",
     "must": "!capable(CAP_SYS_MODULE) || modules_disabled"},
    {"key": "src_bpf", "file": "src/kernel_bpf_syscall.c", "start": 1282, "end": 1291,
     "page": "Linux 6.12, kernel/bpf/syscall.c, map_create()",
     "must": "sysctl_unprivileged_bpf_disabled && !bpf_token_capable(token, CAP_BPF)"},
    {"key": "src_syslog", "file": "src/kernel_printk_printk.c", "start": 626, "end": 651,
     "page": "Linux 6.12, kernel/printk/printk.c, syslog_action_restricted() and check_syslog_permissions()",
     "must": "if (dmesg_restrict)"},
    {"key": "src_acct", "file": "src/kernel_acct.c", "start": 292, "end": 296,
     "page": "Linux 6.12, kernel/acct.c, do_acct_process() caller check",
     "must": "if (!capable(CAP_SYS_PACCT))"},
    {"key": "src_chroot", "file": "src/fs_open.c", "start": 617, "end": 619,
     "page": "Linux 6.12, fs/open.c, ksys_chroot()",
     "must": "if (!ns_capable(current_user_ns(), CAP_SYS_CHROOT))"},
    {"key": "src_resource_setrlimit", "file": "src/cpython_resource.c", "start": 262, "end": 271,
     "page": "CPython 3.12.16, Modules/resource.c, resource_setrlimit_impl()",
     "must": "not allowed to raise maximum limit"},
    {"key": "src_resource_prlimit", "file": "src/cpython_resource.c", "start": 316, "end": 324,
     "page": "CPython 3.12.16, Modules/resource.c, resource_prlimit_impl()",
     "must": "PyErr_SetFromErrno(PyExc_OSError);"},
    {"key": "src_ns_capable", "file": "src/kernel_capability.c", "start": 351, "end": 368,
     "page": "Linux 6.12, kernel/capability.c, ns_capable_common()",
     "must": "capable = security_capable(current_cred(), ns, cap, opts);"},
    {"key": "src_capable", "file": "src/kernel_capability.c", "start": 424, "end": 437,
     "page": "Linux 6.12, kernel/capability.c, capable()",
     "must": "bool capable(int cap)"},
    {"key": "src_inet_bind", "file": "src/net_ipv4_af_inet.c", "start": 509, "end": 514,
     "page": "Linux 6.12, net/ipv4/af_inet.c, __inet_bind()",
     "must": "!ns_capable(net->user_ns, CAP_NET_BIND_SERVICE))"},
    {"key": "src_acl_permission", "file": "src/fs_namei.c", "start": 345, "end": 357,
     "page": "Linux 6.12, fs/namei.c, acl_permission_check()",
     "must": "return (mask & ~mode) ? -EACCES : 0;"},
    {"key": "src_generic_permission", "file": "src/fs_namei.c", "start": 411, "end": 427,
     "page": "Linux 6.12, fs/namei.c, generic_permission()",
     "must": "ret = acl_permission_check(idmap, inode, mask);"},
    {"key": "src_kill_ok_by_cred", "file": "src/kernel_signal.c", "start": 814, "end": 824,
     "page": "Linux 6.12, kernel/signal.c, kill_ok_by_cred()",
     "must": "uid_eq(cred->euid, tcred->suid) ||"},
    {"key": "src_fileattr_owner", "file": "src/fs_ioctl.c", "start": 669, "end": 680,
     "page": "Linux 6.12, fs/ioctl.c, vfs_fileattr_set()",
     "must": "if (!inode_owner_or_capable(idmap, inode))"},
    {"key": "src_inode_owner_or_capable", "file": "src/fs_inode.c", "start": 2524, "end": 2538,
     "page": "Linux 6.12, fs/inode.c, inode_owner_or_capable()",
     "must": "ns_capable(ns, CAP_FOWNER)"},
    {"key": "src_create_user_ns", "file": "src/kernel_user_namespace.c", "start": 82, "end": 96,
     "page": "Linux 6.12, kernel/user_namespace.c, create_user_ns()",
     "must": "ucounts = inc_user_namespaces(parent_ns, owner);"},
    {"key": "src_ucount_inc", "file": "src/kernel_ucount.c", "start": 235, "end": 249,
     "page": "Linux 6.12, kernel/ucount.c, inc_ucount()",
     "must": "atomic_long_inc_below(&iter->ucount[type], max)"},
    {"key": "src_ping_init", "file": "src/net_ipv4_ping.c", "start": 264, "end": 277,
     "page": "Linux 6.12, net/ipv4/ping.c, ping_init_sock()",
     "must": "ret = -EACCES;"},
]


def verify_docs() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in DOC_QUOTES:
        path = SOURCES / record["file"]
        haystack = norm(path.read_text(encoding="utf-8"))
        found = norm(record["must"]) in haystack
        quotes.append({**record, "verified": found, "sha256": _sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def verify_sources() -> tuple[list[dict], list[str]]:
    quotes, missing = [], []
    for record in SOURCE_QUOTES:
        path = SOURCES / record["file"]
        lines = path.read_text(encoding="utf-8").splitlines()
        window = lines[record["start"] - 1:record["end"]]
        text = "\n".join(window)
        found = record["must"].lower() in text.lower() and bool(window)
        quotes.append({**record, "quote": text.strip("\n"), "lines": window,
                       "verified": found, "sha256": _sha(path)})
        if not found:
            missing.append(record["key"])
    return quotes, missing


def _sha(path: pathlib.Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    docs, missing_docs = verify_docs()
    sources, missing_source = verify_sources()
    payload = {
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total": len(docs) + len(sources),
        "verified": sum(1 for q in docs + sources if q["verified"]),
        "docs_total": len(docs), "source_total": len(sources),
        "missing": missing_docs + missing_source,
        "quotes": docs, "source_quotes": sources,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"docs {len(docs)} ({len(missing_docs)} missing), sources {len(sources)} "
          f"({len(missing_source)} missing)")
    for key in missing_docs + missing_source:
        print("  MISSING", key)


if __name__ == "__main__":
    main()
