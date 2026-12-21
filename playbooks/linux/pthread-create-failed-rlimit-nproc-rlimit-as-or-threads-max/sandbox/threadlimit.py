"""threadlimit.py - read the ceiling before the next thread fails.

Standard library only. The module reads what the kernel and glibc already expose
(/proc/self/limits, /proc/self/status, /proc/sys/kernel/threads-max, the per-UID thread
count) and says which limit will refuse the next thread, before pthread_create returns EAGAIN.

    import threadlimit
    snap = threadlimit.snapshot()
    print(threadlimit.budget(snap))
"""
from __future__ import annotations

import errno
import os
import platform
import re
from dataclasses import dataclass

# /proc/self/limits label -> short key used by this module.
LIMIT_KEYS = {
    "Max processes": "nproc",
    "Max address space": "as",
    "Max stack size": "stack",
    "Max open files": "nofile",
    "Max data size": "data",
}

# One thread costs its stack plus 20 KiB of TLS, guard and bookkeeping mappings,
# measured at 8 MiB (8,212 KiB), 1 MiB (1,044 KiB) and 64 KiB (84 KiB).
THREAD_OVERHEAD_BYTES = 20 * 1024
# With RLIMIT_STACK unlimited, pthread_create(3) gives a new thread a per-architecture
# default: 2 MiB on most architectures, 4 MiB on POWER and Sparc-64.
UNLIMITED_STACK_BYTES = 2 * 1024 * 1024
BIG_STACK_ARCHITECTURES = ("ppc64", "ppc64le", "sparc64")
# A glibc thread that allocates takes a 64 MiB malloc arena when one is free.
ARENA_BYTES = 64 * 1024 * 1024
# glibc caps arenas at 8 per core by default.
ARENAS_PER_CORE = 8

_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Limit:
    """One line of /proc/self/limits. An unlimited soft or hard value is None."""

    soft: int | None
    hard: int | None
    unit: str = "bytes"

    @property
    def unlimited(self) -> bool:
        return self.soft is None


def _value(token: str) -> int | None:
    return None if token == "unlimited" else int(token)


def parse_limits(text: str) -> dict[str, Limit]:
    """Parse the text of /proc/self/limits into {short key: Limit}.

    Only the five keys in LIMIT_KEYS are returned; unknown labels are skipped.
    """
    limits: dict[str, Limit] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("Limit "):
            continue
        columns = _SPACE.split(line)
        # Labels are one or more words; soft and hard are the two tokens before the unit.
        if len(columns) < 3:
            continue
        unit = columns[-1] if len(columns) >= 4 else ""
        soft_token, hard_token = columns[-3], columns[-2]
        label = " ".join(columns[:-3]) if len(columns) >= 4 else columns[0]
        key = LIMIT_KEYS.get(label)
        if key is None:
            continue
        try:
            limits[key] = Limit(_value(soft_token), _value(hard_token), unit)
        except ValueError:
            continue
    return limits


def parse_status(text: str) -> dict[str, int]:
    """Pick the thread and address-space fields out of /proc/self/status."""
    wanted = {"Threads": "threads", "VmSize": "vmsize_kb", "VmPeak": "vmpeak_kb",
              "VmRSS": "vmrss_kb"}
    out: dict[str, int] = {}
    for line in text.splitlines():
        name, _, rest = line.partition(":")
        key = wanted.get(name)
        if key is not None:
            out[key] = int(rest.split()[0])
    return out


def threads_owned(uid: int | None = None, proc_root: str = "/proc") -> int:
    """Sum Threads over every process in this PID namespace owned by the real UID.

    This is the /proc view of the caller's PID namespace. RLIMIT_NPROC itself is counted
    per real UID in the user namespace (ucounts); a container that shares its host's user
    namespace can own more threads than its /proc lists.
    """
    wanted = str(os.getuid() if uid is None else uid)
    total = 0
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return 0
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(os.path.join(proc_root, entry, "status"), encoding="utf-8") as handle:
                text = handle.read()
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


def threads_total(proc_root: str = "/proc") -> int:
    """Sum Threads over every process visible in this PID namespace, all UIDs.

    The kernel's threads-max counts every thread in the system; inside a container this
    sum sees only the container's PID namespace.
    """
    total = 0
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return 0
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(os.path.join(proc_root, entry, "status"), encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("Threads:"):
                        total += int(line.split()[1])
                        break
        except OSError:
            continue
    return total


def thread_cost_bytes(stack_bytes: int | None, arena: bool = False,
                      machine: str | None = None) -> int:
    """Address space one more thread costs: its stack, 20 KiB of bookkeeping, and
    optionally a 64 MiB glibc malloc arena.

    stack_bytes is the RLIMIT_STACK soft limit in bytes. None means RLIMIT_STACK is
    unlimited: pthread_create(3) then gives new threads a per-architecture default, 2 MiB
    on most architectures and 4 MiB on POWER and Sparc-64 (machine selects that case).
    """
    if stack_bytes is None:
        arch = platform.machine() if machine is None else machine
        stack = (UNLIMITED_STACK_BYTES * 2 if arch in BIG_STACK_ARCHITECTURES
                 else UNLIMITED_STACK_BYTES)
    else:
        stack = stack_bytes
    return stack + THREAD_OVERHEAD_BYTES + (ARENA_BYTES if arena else 0)


def budget(nproc: int | None, owned: int, as_bytes: int | None, vmsize_bytes: int,
           stack_bytes: int | None = None, arena: bool = False,
           threads_max: int | None = None, threads_total: int | None = None) -> dict:
    """How many more threads each limit allows, and which one binds first.

    nproc is the RLIMIT_NPROC soft limit (None for unlimited) and owned is the number of
    threads the real UID owns now (including the calling thread). as_bytes is the
    RLIMIT_AS soft limit in bytes (None for unlimited). threads_total is the number of
    threads the kernel has now, for the system-wide threads-max.
    """
    per_thread = thread_cost_bytes(stack_bytes, arena)
    by_nproc = None if nproc is None else max(0, nproc - owned)
    by_as = None if as_bytes is None else max(0, (as_bytes - vmsize_bytes) // per_thread)
    by_kernel = (None if threads_max is None or threads_total is None
                 else max(0, threads_max - threads_total))
    named = [("nproc", by_nproc), ("as", by_as), ("threads-max", by_kernel)]
    available = [(name, value) for name, value in named if value is not None]
    binding = min(available, key=lambda pair: pair[1])[0] if available else None
    return {"per_thread_bytes": per_thread, "nproc": by_nproc, "as": by_as,
            "threads-max": by_kernel, "binding": binding,
            "headroom": min((value for _, value in available), default=None)}


def classify(exc: BaseException) -> dict:
    """Name the layer that refused a new thread or process from the exception alone."""
    number = getattr(exc, "errno", None)
    text = str(exc)
    if isinstance(exc, ValueError) and "size not valid" in text:
        return {"kind": "stack_size", "errno": None, "layer": "threading.stack_size",
                "limits": ("PTHREAD_STACK_MIN",)}
    if isinstance(exc, RuntimeError) and "can't start new thread" in text:
        return {"kind": "thread", "errno": errno.EAGAIN, "layer": "pthread_create",
                "limits": ("RLIMIT_NPROC", "RLIMIT_AS", "threads-max", "pid_max")}
    if isinstance(exc, BlockingIOError) and number == errno.EAGAIN:
        return {"kind": "fork", "errno": number, "layer": "fork",
                "limits": ("RLIMIT_NPROC", "threads-max", "pid_max", "pids.max")}
    if isinstance(exc, OSError) and number == errno.ENOMEM:
        return {"kind": "memory", "errno": number, "layer": "allocation",
                "limits": ("RLIMIT_AS", "memory",)}
    return {"kind": "other", "errno": number, "layer": type(exc).__name__, "limits": ()}


def parse_bash_fork(stderr: str) -> dict:
    """Count the retry lines bash writes before it gives up on fork."""
    lines = [line for line in stderr.splitlines() if line.strip()]
    retries = [line for line in lines if "fork: retry:" in line]
    final = [line for line in lines if line.startswith("bash: fork: ")
             and "fork: retry:" not in line]
    message = ""
    if lines:
        message = lines[-1].split(": ", 2)[-1]
    return {"retries": len(retries), "final": bool(final), "lines": len(lines),
            "message": message}


def threads_max(path: str = "/proc/sys/kernel/threads-max") -> int | None:
    try:
        with open(path, encoding="utf-8") as handle:
            return int(handle.read().strip())
    except (OSError, ValueError):
        return None


def snapshot(proc_root: str = "/proc", uid: int | None = None) -> dict:
    """Read the limits, status and per-UID count once and return them together."""
    with open(os.path.join(proc_root, "self", "limits"), encoding="utf-8") as handle:
        limits = parse_limits(handle.read())
    with open(os.path.join(proc_root, "self", "status"), encoding="utf-8") as handle:
        status = parse_status(handle.read())
    return {"limits": limits, "status": status, "owned": threads_owned(uid, proc_root),
            "threads_max": threads_max(os.path.join(proc_root, "sys", "kernel",
                                                    "threads-max"))}


def plan(snap: dict, stack_bytes: int | None = None, arena: bool = False,
         threads_total: int | None = None) -> dict:
    """budget() fed from snapshot()'s fields.

    stack_bytes is an override here, not a cost: None means "use the RLIMIT_STACK soft
    limit the snapshot read", unlike thread_cost_bytes(), where None means the limit is
    unlimited and the cost takes the documented 2 MiB default. Pass a byte count when
    the program sets its own stack, for example with threading.stack_size().
    """
    limits = snap["limits"]
    # None here = take the snapshot's RLIMIT_STACK; thread_cost_bytes(None) = unlimited.
    if stack_bytes is None and "stack" in limits:
        stack_bytes = limits["stack"].soft
    return budget(
        nproc=limits["nproc"].soft if "nproc" in limits else None,
        owned=snap["owned"],
        as_bytes=limits["as"].soft if "as" in limits else None,
        vmsize_bytes=snap["status"].get("vmsize_kb", 0) * 1024,
        stack_bytes=stack_bytes,
        arena=arena,
        threads_max=snap.get("threads_max"),
        threads_total=threads_total,
    )
