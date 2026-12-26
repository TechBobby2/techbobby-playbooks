"""Read the kernel build configuration and check whether the five ENOSYS syscalls exist.

    python3 probes/18_kconfig.py    # writes results/18_kconfig.json

ENOSYS can come from a seccomp filter or from a kernel built without the feature. This
probe records which of the two the sandbox can rule out: the build options in
/proc/config.gz (or /boot/config-<release>) and the __x64_sys_* handlers in
/proc/kallsyms, which are present only when the call was compiled into the running kernel.
"""
from __future__ import annotations

import gzip
import hashlib
import os
import pathlib
import re

from common import save

# The five calls that answered ENOSYS in 02_cells.py and the Kconfig option that builds each.
CANDIDATES = [
    ("add_key", "CONFIG_KEYS"),
    ("keyctl", "CONFIG_KEYS"),
    ("request_key", "CONFIG_KEYS"),
    ("io_uring_setup", "CONFIG_IO_URING"),
    ("clone3", None),          # SYSCALL_DEFINE2(clone3) has no Kconfig guard
]
OPTIONS = [
    "CONFIG_KEYS", "CONFIG_IO_URING", "CONFIG_BPF_SYSCALL", "CONFIG_BPF_UNPRIV_DEFAULT_OFF",
    "CONFIG_SECCOMP", "CONFIG_SECCOMP_FILTER", "CONFIG_PRINTK",
    "CONFIG_USER_NS", "CONFIG_USERFAULTFD", "CONFIG_PERF_EVENTS",
]


def config_text() -> tuple[str | None, str | None, bytes]:
    """The kernel build config: /proc/config.gz first, then /boot/config-<release>."""
    release = os.uname().release
    gz = pathlib.Path("/proc/config.gz")
    if gz.exists():
        raw = gz.read_bytes()
        try:
            return "/proc/config.gz", gzip.decompress(raw).decode("utf-8", "replace"), raw
        except OSError:
            return "/proc/config.gz", None, raw
    for candidate in (f"/boot/config-{release}", "/boot/config"):
        path = pathlib.Path(candidate)
        if path.exists():
            raw = path.read_bytes()
            return candidate, raw.decode("utf-8", "replace"), raw
    return None, None, b""


def option_state(text: str, option: str) -> str:
    if re.search(rf"^{re.escape(option)}=y$", text, re.M):
        return "yes"
    if re.search(rf"^{re.escape(option)}=m$", text, re.M):
        return "module"
    if re.search(rf"^# {re.escape(option)} is not set$", text, re.M):
        return "no"
    return "absent"


def syscall_symbols() -> dict[str, bool]:
    """Which __x64_sys_<name> handlers the running kernel exposes in /proc/kallsyms."""
    path = pathlib.Path("/proc/kallsyms")
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {name: False for name, _ in CANDIDATES}
    return {name: f" __x64_sys_{name}\n" in text for name, _ in CANDIDATES}


def main() -> None:
    release = os.uname().release
    source, text, raw = config_text()
    options = {option: option_state(text, option) for option in OPTIONS} if text else {}
    symbols = syscall_symbols()
    candidates = {}
    for syscall, option in CANDIDATES:
        if option is None:
            state = "unconditional"
            compiled_in = symbols[syscall]
        else:
            state = options.get(option, "unknown")
            compiled_in = state in ("yes", "module")
        candidates[syscall] = {
            "option": option, "state": state, "compiled_in": compiled_in,
            "symbol_present": symbols[syscall],
            "handler": f"__x64_sys_{syscall}",
            "build_exclusion_ruled_out": bool(compiled_in and symbols[syscall]),
        }
    record = {
        "kernel": release,
        "available": text is not None,
        "source": source,
        "sha256": hashlib.sha256(raw).hexdigest() if raw else None,
        "uncompressed_bytes": len(text.encode("utf-8")) if text else 0,
        "lines": text.count("\n") if text else 0,
        "options": options,
        "candidates": candidates,
        "all_compiled_in": all(row["build_exclusion_ruled_out"] for row in candidates.values()),
    }
    save("18_kconfig.json", record)
    print(f"kernel {release} config {source or 'absent'} "
          f"({record['lines']} lines, sha256 {str(record['sha256'])[:16]})")
    for option, state in options.items():
        print(f"  {option:32s} {state}")
    for syscall, row in candidates.items():
        print(f"  {syscall:16s} option={row['option']} state={row['state']} "
              f"compiled_in={row['compiled_in']} symbol={row['symbol_present']} "
              f"ruled_out={row['build_exclusion_ruled_out']}")
    print("all five compiled in:", record["all_compiled_in"])


if __name__ == "__main__":
    main()
