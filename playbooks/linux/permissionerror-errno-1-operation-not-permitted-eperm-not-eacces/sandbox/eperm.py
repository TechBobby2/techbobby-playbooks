#!/usr/bin/env python3
"""eperm.py - name the gate behind PermissionError [Errno 1] Operation not permitted.

Standard library only: a capability table, a /proc/<pid>/status reader, and one
explain() that turns an OSError - or any BaseException, asyncio.CancelledError included -
into the gate, the capability and the next action. EACCES is split by call site: the mode
bits of a file, the privileged-port check in inet_bind(), set_one_prio()'s nice limit and
ping_init_sock()'s ping_group_range all raise the same class.
"""
from __future__ import annotations

import argparse
import errno as errno_mod
import json
import re
import sys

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

GATES = {
    "capability": "grant the named capability or use an unprivileged API",
    "seccomp-or-capability": "name the capability; with none, read Seccomp and the syscall",
    "uid-or-capability": "compare the target's Uid with os.getuid(), or hold CAP_KILL / CAP_SYS_NICE",
    "mode-bits": "EACCES: the mode bits of the file deny the access; fix the owner, group or mode",
    "privileged-port": "EACCES from inet_bind(): a port below 1,024 needs CAP_NET_BIND_SERVICE; "
                       "bind at or above 1,024",
    "nice-value": "EACCES from set_one_prio(): lowering the nice value needs CAP_SYS_NICE",
    "ping-group": "EACCES from ping_init_sock(): add the caller's gid to net.ipv4.ping_group_range",
    "filter-enosys": "ENOSYS: likely a seccomp filter (the call was never executed); a kernel "
                       "built without the option answers the same, so check /proc/config.gz first",
    "other": "not an EPERM or EACCES refusal",
}

SAMPLES = (
    "[Errno 1] Operation not permitted",
    "[Errno 13] Permission denied",
    "[Errno 38] Function not implemented",
    "[Errno 30] Read-only file system: '/etc/resolv.conf'",
)

ENO = re.compile(r"^\[Errno (\d+)\]\s*(.*)$")


def from_text(text: str) -> OSError:
    """Rebuild the OSError that a log line starting with '[Errno N]' describes."""
    match = ENO.match(text.strip())
    if not match:
        raise ValueError(f"not an [Errno N] message: {text!r}")
    return OSError(int(match.group(1)), match.group(2))


def decode(mask: str | int) -> list[str]:
    """Every capability name whose bit is set in a CapEff/CapBnd hex value."""
    value = int(mask, 16) if isinstance(mask, str) else int(mask)
    return [name for bit, name in enumerate(CAPABILITIES) if value >> bit & 1]


def has_capability(mask: str | int, capability: str) -> bool:
    if capability not in CAPABILITIES:
        raise KeyError(f"unknown capability: {capability}")
    bit = CAPABILITIES.index(capability)
    value = int(mask, 16) if isinstance(mask, str) else int(mask)
    return bool(value >> bit & 1)


def parse_status(text: str) -> dict:
    """The fields of /proc/<pid>/status that decide an EPERM: Uid, Cap*, Seccomp."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    uid = fields.get("Uid", "").split()
    eff = fields.get("CapEff", "0")
    bnd = fields.get("CapBnd", "0")
    return {
        "uid": int(uid[0]) if uid else None,
        "cap_eff": eff,
        "cap_bnd": bnd,
        "cap_eff_names": decode(eff),
        "cap_bnd_names": decode(bnd),
        "seccomp": fields.get("Seccomp"),
        "seccomp_filters": fields.get("Seccomp_filters"),
        "no_new_privs": fields.get("NoNewPrivs"),
    }


def gate(exc: BaseException, capability: str | None = None,
         context: str | None = None) -> str:
    """The gate label for any BaseException (it reads getattr(exc, 'errno', None), so a
    CancelledError without an errno comes back as other); a named capability wins over context.
    EACCES is split by call site: context='port' or CAP_NET_BIND_SERVICE is inet_bind()'s
    privileged-port check, context='nice' or CAP_SYS_NICE is set_one_prio(), context='ping'
    is ping_init_sock(); with neither it is a mode-bit refusal."""
    code = getattr(exc, "errno", None)
    if code == errno_mod.EPERM:
        if capability:
            return "capability"
        if context == "uid":
            return "uid-or-capability"
        return "seccomp-or-capability"
    if code == errno_mod.EACCES:
        if capability == "CAP_NET_BIND_SERVICE" or context == "port":
            return "privileged-port"
        if capability == "CAP_SYS_NICE" or context == "nice":
            return "nice-value"
        if context == "ping":
            return "ping-group"
        return "mode-bits"
    if code == errno_mod.ENOSYS:
        return "filter-enosys"
    return "other"


def explain(exc: BaseException, capability: str | None = None,
            status_text: str | None = None, context: str | None = None) -> dict:
    """The errno name, the gate that most likely answered, and the next action.

    Accepts any BaseException, not only OSError. An unknown capability name raises KeyError
    instead of silently reading it as absent from CapBnd and CapEff. With a status text it
    reads both sets: when the named capability is in CapBnd but not in CapEff the action
    says to add it; when it is already in CapEff the action says the bit did not refuse the
    call and names a seccomp filter, an LSM or another gate (ownership, sysctl) instead;
    when it is in neither set the action says it is absent from CapBnd and needs a new
    container or bounding set, not just granting inside this process. NoNewPrivs 1 means
    execve() ignores setuid bits and file capabilities, so setcap cannot help and the action
    says to start the process with the capability in place.
    """
    if capability is not None and capability not in CAPABILITIES:
        raise KeyError(f"unknown capability: {capability}")
    code = getattr(exc, "errno", None)
    kind = gate(exc, capability, context)
    record = {
        "errno": code,
        "name": errno_mod.errorcode.get(code, str(code)),
        "message": " ".join(str(exc).split()),
        "gate": kind,
        "required_capability": capability,
        "action": GATES[kind],
    }
    if status_text:
        status = parse_status(status_text)
        record["no_new_privs"] = status["no_new_privs"]
        already_effective = False
        absent_from_bounding = False
        if capability:
            record["capability_in_bounding"] = capability in status["cap_bnd_names"]
            record["capability_in_effective"] = capability in status["cap_eff_names"]
            if record["capability_in_effective"]:
                already_effective = True
                record["capability_already_effective"] = True
                record["action"] = (f"{capability} is already in CapEff, so the capability bit "
                                    "did not refuse the call: suspect a seccomp filter, an LSM, "
                                    "or another gate (ownership, sysctl)")
            elif record["capability_in_bounding"]:
                record["action"] = f"add {capability} to this process (in CapBnd, not in CapEff)"
            else:
                absent_from_bounding = True
                record["action"] = (f"{capability} is absent from CapBnd: needs a new container "
                                    "or bounding set, not just granting inside this process")
        if (status["no_new_privs"] == "1" and not already_effective and not absent_from_bounding
                and kind in ("capability", "seccomp-or-capability", "uid-or-capability",
                             "privileged-port", "nice-value")):
            record["file_capabilities_blocked"] = True
            record["action"] += ("; NoNewPrivs is 1, so execve() ignores setuid bits and file "
                                 "capabilities: start the process with the capability in place")
    return record


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Name the gate behind errno 1.")
    parser.add_argument("--text", help="an '[Errno N] message' log line")
    parser.add_argument("--cap", dest="capability",
                        help="capability the call requires, e.g. CAP_NET_RAW")
    parser.add_argument("--status", help="path to a /proc/<pid>/status file")
    parser.add_argument("--context", choices=("uid", "port", "nice", "ping"),
                        help="uid: another uid's process; port/nice/ping: the EACCES call site")
    parser.add_argument("--json", action="store_true", help="print one JSON dictionary")
    args = parser.parse_args(argv)
    if args.text:
        status_text = None
        if args.status:
            with open(args.status, encoding="utf-8") as handle:
                status_text = handle.read()
        record = explain(from_text(args.text), args.capability, status_text, args.context)
        if args.json:
            print(json.dumps(record, ensure_ascii=False, sort_keys=True))
        else:
            print(f"{record['name']} ({record['errno']}): gate {record['gate']} - "
                  f"{record['action']}")
        return 0
    for sample in SAMPLES:
        record = explain(from_text(sample))
        print(f"{record['name']} ({record['errno']}): gate {record['gate']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
