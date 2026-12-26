"""What resource.setrlimit() does with a hard-limit raise: the setrlimit() call runs first.

CPython's Modules/resource.c calls setrlimit(); on errno == EPERM it raises ValueError, and
on EINVAL its other ValueError. The same arguments through resource.prlimit() (no EPERM
mapping) and through libc setrlimit() show which errno the kernel actually returned.

    python3 probes/16_setrlimit.py    # writes results/16_setrlimit.json
"""
from __future__ import annotations

import ctypes
import errno as errno_mod
import resource
import shutil

from common import run_isolated, save

RLIMIT_NOFILE = resource.RLIMIT_NOFILE
RUNS = 5


class Rlimit(ctypes.Structure):
    _fields_ = [("rlim_cur", ctypes.c_ulong), ("rlim_max", ctypes.c_ulong)]


def libc():
    return ctypes.CDLL(None, use_errno=True)


def raise_hard():
    _, hard = resource.getrlimit(RLIMIT_NOFILE)
    resource.setrlimit(RLIMIT_NOFILE, (hard + 10, hard + 10))


def prlimit_raise():
    _, hard = resource.getrlimit(RLIMIT_NOFILE)
    resource.prlimit(0, RLIMIT_NOFILE, (hard + 10, hard + 10))


def soft_above_max():
    _, hard = resource.getrlimit(RLIMIT_NOFILE)
    resource.setrlimit(RLIMIT_NOFILE, (hard + 10, hard))


def lower_soft():
    soft, hard = resource.getrlimit(RLIMIT_NOFILE)
    resource.setrlimit(RLIMIT_NOFILE, (min(soft, 512), hard))


def libc_call(cur: int, mx: int, prlimit: bool = False) -> dict:
    rl = Rlimit(cur, mx)
    ctypes.set_errno(0)
    if prlimit:
        rc = libc().prlimit64(ctypes.c_int(0), ctypes.c_int(RLIMIT_NOFILE), ctypes.byref(rl),
                              ctypes.c_void_p(0))
    else:
        rc = libc().setrlimit(ctypes.c_int(RLIMIT_NOFILE), ctypes.byref(rl))
    code = ctypes.get_errno()
    return {"rc": int(rc), "errno": code,
            "errno_name": errno_mod.errorcode.get(code) if code else None}


def repeat(fn) -> dict:
    rows = [fn() for _ in range(RUNS)]
    keys = ("rc", "errno", "errno_name")
    if all(set(row) >= set(keys) for row in rows):
        first = rows[0]
        identical = len({tuple(row[k] for k in keys) for row in rows}) == 1
        return {**first, "runs": RUNS, "identical_runs": RUNS if identical else 1}
    return {"runs": RUNS, "rows": rows}


def repeat_isolated(fn) -> dict:
    rows = [run_isolated(fn) for _ in range(RUNS)]
    signatures = [("ok" if row.get("ok") else
                   f"{row.get('class')}:{row.get('errno')}:{row.get('message')}") for row in rows]
    first = dict(rows[0])
    first["runs"] = RUNS
    first["identical_runs"] = (RUNS if len(set(signatures)) == 1
                               else max(signatures.count(sig) for sig in set(signatures)))
    return first


def main() -> None:
    soft, hard = resource.getrlimit(RLIMIT_NOFILE)
    payload = {
        "meta": {"runs_each": RUNS, "strace": shutil.which("strace"),
                 "ptrace_note": "ptrace(PTRACE_TRACEME) answered EPERM in 02_cells.json, so a "
                                "tracer cannot attach in this sandbox either"},
        "rlimit": {"soft": soft, "hard": hard},
        "cases": {
            "setrlimit_raise": repeat_isolated(raise_hard),
            "prlimit_raise": repeat_isolated(prlimit_raise),
            "setrlimit_soft_above_max": repeat_isolated(soft_above_max),
            "setrlimit_lower": repeat_isolated(lower_soft),
        },
        "libc": {
            "setrlimit_raise": repeat(lambda: libc_call(hard + 10, hard + 10)),
            "setrlimit_soft_above_max": repeat(lambda: libc_call(hard + 10, hard)),
            "prlimit64_raise": repeat(lambda: libc_call(hard + 10, hard + 10, prlimit=True)),
            "setrlimit_lower": repeat(lambda: libc_call(min(soft, 512), hard)),
        },
    }
    save("16_setrlimit.json", payload)
    for name, record in payload["cases"].items():
        print(f"{name:26s} {record.get('class') or 'ok':16s} {record.get('message', '')!r}")
    for name, record in payload["libc"].items():
        print(f"libc {name:24s} rc={record['rc']} errno={record['errno']} "
              f"{record['errno_name']} identical {record['identical_runs']}/{RUNS}")


if __name__ == "__main__":
    main()
