"""The ceiling scan: for each rlimit profile and allocator, the largest whole MiB that succeeds.

    python3 probes/02_ceiling.py    # writes results/02_ceiling.json (about 2 minutes)

Every probe is a fresh child process that sets its own rlimit, allocates once and reports the
VmSize / VmData / VmRSS it held at that moment. Five repeats per cell; the ceiling is the
largest whole MiB the allocator accepted before the first MiB that raised.
"""
from __future__ import annotations

import json
import subprocess
import sys

from common import save

CHILD = r"""
import json, os, resource, sys
alloc, profile, limit_mib, ask_mib = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
MIB = 1024 * 1024
def vm():
    out = {}
    for line in open("/proc/self/status"):
        if line.startswith(("VmSize:", "VmRSS:", "VmData:")):
            k, v = line.split(":", 1)
            out[k.strip().lower()] = int(v.split()[0]) // 1024
    return out
if profile == "data":
    resource.setrlimit(resource.RLIMIT_DATA, (limit_mib * MIB, limit_mib * MIB))
elif profile == "as":
    resource.setrlimit(resource.RLIMIT_AS, (limit_mib * MIB, limit_mib * MIB))
nbytes = ask_mib * MIB
before = vm()
out = {"alloc": alloc, "ask_mib": ask_mib}
try:
    if alloc == "bytearray":
        buf = bytearray(nbytes)
        out["bytes"] = len(buf)
        del buf
    elif alloc == "list_zeros":
        items = [0] * (nbytes // 8)
        out["items"] = len(items)
        del items
    elif alloc == "numpy_zeros":
        import numpy as np
        after_import = vm()
        out["after_import"] = after_import
        arr = np.zeros(nbytes // 8, dtype=np.float64)
        out["bytes"] = int(arr.nbytes)
        del arr
    elif alloc == "mmap_private":
        import mmap
        after_import = vm()
        out["after_import"] = after_import
        mm = mmap.mmap(-1, nbytes, flags=mmap.MAP_PRIVATE,
                       prot=mmap.PROT_READ | mmap.PROT_WRITE)
        out["bytes"] = len(mm)
        mm.close()
    out["ok"] = True
    out["before"] = before
    out["after"] = vm()
except BaseException as exc:
    cls = type(exc)
    out["ok"] = False
    out["class"] = cls.__name__
    out["qualname"] = getattr(cls, "__qualname__", cls.__name__)
    out["module"] = cls.__module__
    out["message"] = " ".join(str(exc).split())[:200]
    out["errno"] = exc.errno if isinstance(getattr(exc, "errno", None), int) else None
print(json.dumps(out))
"""

PROFILES = [
    # key, rlimit kind passed to the child, limit in MiB (None = inherit host limits)
    ("inherit", "none", None, "data"),
    ("data_1024", "data", 1024, "data"),
    ("data_512", "data", 512, "data"),
    ("data_256", "data", 256, "data"),
    ("as_1024", "as", 1024, "as"),
    ("as_512", "as", 512, "as"),
]
ALLOCATORS = ["bytearray", "list_zeros", "numpy_zeros", "mmap_private"]
REPEATS = 5
WINDOW_MIB = 48
HOST_DATA_MIB = 2048


def child(alloc: str, profile: str, limit_mib: int, ask_mib: int,
          env: dict | None = None) -> dict:
    run_env = None
    if env:
        import os
        run_env = {**os.environ, **env}
    done = subprocess.run(
        [sys.executable, "-c", CHILD, alloc, profile, str(limit_mib), str(ask_mib)],
        capture_output=True, text=True, timeout=120, env=run_env)
    lines = [line for line in done.stdout.splitlines() if line.strip()]
    if not lines:
        return {"ok": False, "class": "NoOutput", "module": "", "message": done.stderr[-200:],
                "ask_mib": ask_mib}
    return json.loads(lines[-1])


def baseline(alloc: str, profile: str, limit_mib: int, env: dict | None = None) -> dict:
    """The child's own memory before any allocation (ask 0)."""
    row = child(alloc, profile, limit_mib, 0, env=env)
    return {"before": row.get("before", {}), "after_import": row.get("after_import", {})}


def search(alloc: str, profile: str, limit_mib: int, metric: str,
           env: dict | None = None) -> dict:
    base = baseline(alloc, profile, limit_mib, env=env)
    vm = base["after_import"] or base["before"]
    used = vm.get(metric, 0)
    hi = max(1, min(limit_mib, limit_mib - used + 4))
    lo = max(1, hi - WINDOW_MIB)
    first = child(alloc, profile, limit_mib, lo, env=env)
    while not first.get("ok") and lo > 1:
        hi = lo
        lo = max(1, lo - WINDOW_MIB)
        first = child(alloc, profile, limit_mib, lo, env=env)
    if not first.get("ok"):
        return {"ceiling_mib": 0, "lo_failed": first, "baseline": base}
    banned = (lo, hi)
    while banned[0] + 1 < banned[1]:
        mid = (banned[0] + banned[1]) // 2
        row = child(alloc, profile, limit_mib, mid, env=env)
        if row.get("ok"):
            banned = (mid, banned[1])
        else:
            banned = (banned[0], mid)
    ceiling = banned[0]
    at_ceiling = child(alloc, profile, limit_mib, ceiling, env=env)
    above = child(alloc, profile, limit_mib, ceiling + 1, env=env)
    return {"ceiling_mib": ceiling, "at_ceiling": at_ceiling, "first_failure": above,
            "baseline": base}


def main() -> None:
    cells = {}
    for pkey, profile, limit_mib, metric in PROFILES:
        for alloc in ALLOCATORS:
            runs = []
            for _ in range(REPEATS):
                runs.append(search(alloc, profile,
                                   limit_mib if limit_mib is not None else HOST_DATA_MIB,
                                   f"vm{metric}"))
            ceilings = [row["ceiling_mib"] for row in runs]
            first = runs[0]["first_failure"]
            cells[f"{pkey}.{alloc}"] = {
                "profile": pkey, "rlimit_kind": profile,
                "limit_mib": limit_mib if limit_mib is not None else HOST_DATA_MIB,
                "allocator": alloc, "metric": f"vm{metric}",
                "runs": REPEATS,
                "ceiling_mib_runs": ceilings,
                "ceiling_mib": max(set(ceilings), key=ceilings.count) if len(set(ceilings)) == 1
                else sorted(ceilings)[len(ceilings) // 2],
                "ceiling_min_mib": min(ceilings), "ceiling_max_mib": max(ceilings),
                "identical_runs": sum(1 for value in ceilings if value == ceilings[0]),
                "baseline_vmdata_mib": runs[0]["baseline"]["before"].get("vmdata", 0),
                "after_import_vmdata_mib": runs[0]["baseline"]["after_import"].get(
                    "vmdata", runs[0]["baseline"]["before"].get("vmdata", 0)),
                "baseline_vmsize_mib": runs[0]["baseline"]["before"].get("vmsize", 0),
                "after_import_vmsize_mib": runs[0]["baseline"]["after_import"].get(
                    "vmsize", runs[0]["baseline"]["before"].get("vmsize", 0)),
                "first_failure_mib": runs[0]["ceiling_mib"] + 1,
                "first_failure_class": first.get("class"),
                "first_failure_module": first.get("module"),
                "first_failure_message": first.get("message"),
                "first_failure_errno": first.get("errno"),
                "at_ceiling_vmdata_mib": runs[0]["at_ceiling"].get("after", {}).get(
                    "vmdata", 0),
                "at_ceiling_vmsize_mib": runs[0]["at_ceiling"].get("after", {}).get(
                    "vmsize", 0),
                "at_ceiling_vmrss_mib": runs[0]["at_ceiling"].get("after", {}).get(
                    "vmrss", 0),
            }
            row = cells[f"{pkey}.{alloc}"]
            print(f"{pkey:<10} {alloc:<14} ceiling {row['ceiling_mib']:>5} MiB "
                  f"(runs {ceilings}) fail {row['first_failure_mib']} MiB "
                  f"{row['first_failure_class']} {row['first_failure_message'][:60]!r}")
    payload = {
        "meta": {"profiles": len(PROFILES), "allocators": len(ALLOCATORS),
                 "cells": len(cells), "runs_each": REPEATS,
                 "host_data_mib": HOST_DATA_MIB},
        "profiles": {pkey: {"rlimit_kind": kind, "limit_mib": limit_mib or HOST_DATA_MIB}
                     for pkey, kind, limit_mib, _ in PROFILES},
        "allocators": ALLOCATORS,
        "cells": cells,
    }
    save("02_ceiling.json", payload)
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
