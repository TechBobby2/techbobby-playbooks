"""Boundary cells: which limit binds, what is resident, and what the neighbours raise.

    python3 probes/04_boundary.py    # writes results/04_boundary.json (about a minute)

Each cell runs in its own forked child and keeps its objects alive while it reads
/proc/self/status, so VmData, VmSize and VmRSS are the numbers the allocation left behind.
"""
from __future__ import annotations

from common import GIB, MIB, run_isolated, save, vm

REPEATS = 5


def _attempt(fn) -> dict:
    base = vm()
    after_import = None
    try:
        detail = fn(base)
        return {"outcome": "ok", **detail}
    except BaseException as exc:                                       # noqa: BLE001
        cls = type(exc)
        return {"outcome": cls.__name__, "class": cls.__name__,
                "qualname": getattr(cls, "__qualname__", cls.__name__),
                "module": cls.__module__, "message": " ".join(str(exc).split())[:200],
                "errno": exc.errno if isinstance(getattr(exc, "errno", None), int) else None,
                "is_memory_error": isinstance(exc, MemoryError),
                "after_import": after_import, "after": vm()}


def _snap(base: dict, after_import: dict | None, moment: dict) -> dict:
    return {"base": base, "after_import": after_import, "moment": moment,
            "vmdata_delta_import_mib": (after_import["vmdata_mib"] - base["vmdata_mib"]
                                        if after_import else 0),
            "vmdata_delta_mib": moment["vmdata_mib"] - base["vmdata_mib"],
            "vmsize_delta_mib": moment["vmsize_mib"] - base["vmsize_mib"],
            "vmrss_delta_mib": moment["vmrss_mib"] - base["vmrss_mib"],
            "moment_vmdata_mib": moment["vmdata_mib"],
            "moment_vmsize_mib": moment["vmsize_mib"],
            "moment_vmrss_mib": moment["vmrss_mib"]}


def host_zeros_1gib(base) -> dict:
    import numpy as np
    after_import = vm()
    arr = np.zeros(1 * GIB // 8, dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes), "first": float(arr[0])}


def host_zeros_1gib_touched(base) -> dict:
    import numpy as np
    after_import = vm()
    arr = np.zeros(1 * GIB // 8, dtype=np.float64)
    arr[:] = 1.0
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes), "last": float(arr[-1])}


def host_bytearray_3gib(base) -> dict:
    buf = bytearray(3 * GIB)
    return {"bytes": len(buf), "after": vm()}


def host_as_4g_2g5_bytearray(base) -> dict:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (4 * GIB, 4 * GIB))
    soft, hard = resource.getrlimit(resource.RLIMIT_DATA)
    buf = bytearray(5 * GIB // 2)
    return {"bytes": len(buf), "data_soft": soft, "data_hard": hard}


def rss_64m_bytearray_512m_touched(base) -> dict:
    import resource
    resource.setrlimit(resource.RLIMIT_RSS, (64 * MIB, 64 * MIB))
    buf = bytearray(512 * MIB)
    for offset in range(0, len(buf), 4096):
        buf[offset] = 1
    snap = _snap(base, None, vm())
    limit = resource.getrlimit(resource.RLIMIT_RSS)
    return {**snap, "bytes": len(buf), "rss_limit_mib": limit[0] // MIB}


def data_512_mmap_shared_512m(base) -> dict:
    import mmap
    import resource
    resource.setrlimit(resource.RLIMIT_DATA, (512 * MIB, 512 * MIB))
    mm = mmap.mmap(-1, 512 * MIB)
    snap = _snap(base, None, vm())
    size = len(mm)
    mm.close()
    return {**snap, "bytes": size, "flags": "MAP_SHARED"}


def data_512_mmap_private_512m(base) -> dict:
    import mmap
    import resource
    resource.setrlimit(resource.RLIMIT_DATA, (512 * MIB, 512 * MIB))
    mm = mmap.mmap(-1, 512 * MIB, flags=mmap.MAP_PRIVATE,
                   prot=mmap.PROT_READ | mmap.PROT_WRITE)
    size = len(mm)
    mm.close()
    return {"bytes": size, "flags": "MAP_PRIVATE", "after": vm()}


def data_512_mmap_private_256m(base) -> dict:
    import mmap
    import resource
    resource.setrlimit(resource.RLIMIT_DATA, (512 * MIB, 512 * MIB))
    mm = mmap.mmap(-1, 256 * MIB, flags=mmap.MAP_PRIVATE,
                   prot=mmap.PROT_READ | mmap.PROT_WRITE)
    for offset in range(0, 256 * MIB, 4096):
        mm[offset] = 1
    snap = _snap(base, None, vm())
    size = len(mm)
    mm.close()
    return {**snap, "bytes": size, "flags": "MAP_PRIVATE"}


def host_float64_2gib_ones(base) -> dict:
    import numpy as np
    after_import = vm()
    arr = np.ones((16384, 16384), dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes), "dtype": str(arr.dtype)}


def host_float32_1gib_ones(base) -> dict:
    import numpy as np
    after_import = vm()
    arr = np.ones((16384, 16384), dtype=np.float32)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes), "dtype": str(arr.dtype)}


def data_512_zeros_20m(base) -> dict:
    import resource
    import numpy as np
    resource.setrlimit(resource.RLIMIT_DATA, (512 * MIB, 512 * MIB))
    after_import = vm()
    arr = np.zeros(20_000_000, dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes)}


def data_512_np_zeros_400m(base) -> dict:
    import resource
    import numpy as np
    resource.setrlimit(resource.RLIMIT_DATA, (512 * MIB, 512 * MIB))
    after_import = vm()
    arr = np.zeros(400 * MIB // 8, dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes)}


def as_512_np_zeros_400m(base) -> dict:
    import resource
    import numpy as np
    resource.setrlimit(resource.RLIMIT_AS, (512 * MIB, 512 * MIB))
    after_import = vm()
    arr = np.zeros(400 * MIB // 8, dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes)}


def data_512_np_zeros_300m(base) -> dict:
    import resource
    import numpy as np
    resource.setrlimit(resource.RLIMIT_DATA, (512 * MIB, 512 * MIB))
    after_import = vm()
    arr = np.zeros(300 * MIB // 8, dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes)}


def as_512_np_zeros_300m(base) -> dict:
    import resource
    import numpy as np
    resource.setrlimit(resource.RLIMIT_AS, (512 * MIB, 512 * MIB))
    after_import = vm()
    arr = np.zeros(300 * MIB // 8, dtype=np.float64)
    snap = _snap(base, after_import, vm())
    return {**snap, "bytes": int(arr.nbytes)}


CELLS = [
    ("host_zeros_1gib", host_zeros_1gib),
    ("host_zeros_1gib_touched", host_zeros_1gib_touched),
    ("host_bytearray_3gib", host_bytearray_3gib),
    ("host_as_4g_2g5_bytearray", host_as_4g_2g5_bytearray),
    ("rss_64m_bytearray_512m_touched", rss_64m_bytearray_512m_touched),
    ("data_512_mmap_shared_512m", data_512_mmap_shared_512m),
    ("data_512_mmap_private_512m", data_512_mmap_private_512m),
    ("data_512_mmap_private_256m", data_512_mmap_private_256m),
    ("host_float64_2gib_ones", host_float64_2gib_ones),
    ("host_float32_1gib_ones", host_float32_1gib_ones),
    ("data_512_zeros_20m", data_512_zeros_20m),
    ("data_512_np_zeros_400m", data_512_np_zeros_400m),
    ("as_512_np_zeros_400m", as_512_np_zeros_400m),
    ("data_512_np_zeros_300m", data_512_np_zeros_300m),
    ("as_512_np_zeros_300m", as_512_np_zeros_300m),
]


def main() -> None:
    cells = {}
    for name, fn in CELLS:
        rows = []
        for _ in range(REPEATS):
            result = run_isolated(lambda fn=fn: _attempt(fn))
            rows.append(result.get("result", result))
        first = rows[0]
        identical = sum(1 for row in rows if row == first)
        diff_fields = sorted(key for key in first
                             if any(row.get(key) != first[key] for row in rows))
        varying = {key: [row.get(key) for row in rows]
                   for key in ("moment_vmrss_mib", "moment_vmdata_mib", "moment_vmsize_mib",
                               "vmrss_delta_mib", "vmdata_delta_mib")
                   if len({row.get(key) for row in rows}) > 1}
        cells[name] = {"runs": REPEATS, "identical_runs": identical,
                       "diff_fields": diff_fields, "varying_runs": varying, **first}
        print(f"{name:<32} {first['outcome']:<12} "
              f"{first.get('message', '')[:52]!r} rss={first.get('moment_vmrss_mib', first.get('after', {}).get('vmrss_mib', 0))} "
              f"data={first.get('moment_vmdata_mib', first.get('after', {}).get('vmdata_mib', 0))} "
              f"identical {identical}/{REPEATS}")
    save("04_boundary.json", {"meta": {"cells": len(CELLS), "runs_each": REPEATS},
                              "cells": cells})
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
