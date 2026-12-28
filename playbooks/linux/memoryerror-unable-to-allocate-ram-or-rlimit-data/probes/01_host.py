"""Host, interpreter, rlimit and numpy facts for the MemoryError run.

    python3 probes/01_host.py    # writes results/01_host.json
"""
from __future__ import annotations

import json
import os
import platform
import resource
import subprocess
import sys

from common import describe, save

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def meminfo() -> dict:
    fields = {}
    with open("/proc/meminfo", encoding="utf-8") as handle:
        for line in handle:
            key, _, rest = line.partition(":")
            number = rest.split()[0] if rest.split() else "0"
            if key in ("MemTotal", "MemAvailable", "CommitLimit", "Committed_AS",
                       "PageSize"):
                fields[key] = int(number) // 1024 if key != "PageSize" else int(number)
    return fields


def sysctl(name: str):
    path = "/proc/sys/" + name.replace(".", "/")
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read().strip()
    except OSError:
        return None


def rlimit(name: str) -> dict:
    soft, hard = resource.getrlimit(getattr(resource, name))
    return {"soft": None if soft == resource.RLIM_INFINITY else soft,
            "hard": None if hard == resource.RLIM_INFINITY else hard,
            "infinite": soft == resource.RLIM_INFINITY,
            "mib": None if soft == resource.RLIM_INFINITY else soft // (1024 * 1024)}


def baseline() -> dict:
    """VmData / VmSize of a clean child before and after importing numpy."""
    code = (
        "import json\n"
        "def vm():\n"
        "    out = {}\n"
        "    for line in open('/proc/self/status'):\n"
        "        if line.startswith(('VmSize:', 'VmRSS:', 'VmData:')):\n"
        "            k, v = line.split(':', 1); out[k] = int(v.split()[0]) // 1024\n"
        "    return out\n"
        "before = vm()\n"
        "import numpy\n"
        "after = vm()\n"
        "print(json.dumps({'before': before, 'after': after}))\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          timeout=60)
    return json.loads(done.stdout.strip())


def main() -> None:
    import numpy as np
    import numpy._core._exceptions as np_exc

    host = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "libc": " ".join(platform.libc_ver()) if platform.libc_ver() else "glibc",
        "cpus": os.cpu_count(),
        "mem_total_kb": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1024,
        "mem": meminfo(),
        "uid": os.getuid(), "euid": os.geteuid(), "gid": os.getgid(),
        "pid": os.getpid(), "ppid": os.getppid(),
        "hostname": platform.node(),
        "sysctl": {
            "overcommit_memory": sysctl("vm.overcommit_memory"),
            "overcommit_ratio": sysctl("vm.overcommit_ratio"),
            "overcommit_kbytes": sysctl("vm.overcommit_kbytes"),
            "max_map_count": sysctl("vm.max_map_count"),
        },
        "cgroup": {
            "path": open("/proc/self/cgroup", encoding="utf-8").read().strip(),
            "memory_max_present": os.path.exists("/sys/fs/cgroup/memory.max"),
            "memory_max": (open("/sys/fs/cgroup/memory.max", encoding="utf-8").read().strip()
                           if os.path.exists("/sys/fs/cgroup/memory.max") else None),
        },
        "rlimits": {name: rlimit(name) for name in
                    ("RLIMIT_DATA", "RLIMIT_AS", "RLIMIT_RSS", "RLIMIT_STACK",
                     "RLIMIT_NPROC", "RLIMIT_NOFILE")},
        "numpy": {
            "version": np.__version__,
            "file": np.__file__,
            "array_memory_error_module": np_exc._ArrayMemoryError.__module__,
            "array_memory_error_name": np_exc._ArrayMemoryError.__name__,
            "array_memory_error_qualname": np_exc._ArrayMemoryError.__qualname__,
            "array_memory_error_mro": " -> ".join(
                cls.__name__ for cls in np_exc._ArrayMemoryError.__mro__),
            "array_memory_error_mro_qualnames": " -> ".join(
                cls.__qualname__ for cls in np_exc._ArrayMemoryError.__mro__),
            "array_memory_error_is_memory_error": issubclass(
                np_exc._ArrayMemoryError, MemoryError),
            "array_memory_error_is_builtin": np_exc._ArrayMemoryError is MemoryError,
            "array_memory_error_bases": [cls.__name__ for cls in
                                         np_exc._ArrayMemoryError.__bases__],
        },
        "exceptions": {
            "memory_error_module": MemoryError.__module__,
            "memory_error_name": MemoryError.__name__,
            "memory_error_mro": " -> ".join(cls.__name__ for cls in MemoryError.__mro__),
            "memory_error_doc": (MemoryError.__doc__ or "").strip(),
            "empty_message": repr(str(MemoryError())),
            "empty_args": list(MemoryError().args),
        },
        "versions": {"pytest": version_of("pytest"), "pyflakes": version_of("pyflakes")},
        "baseline": baseline(),
    }

    # One real numpy MemoryError, caught, for the record.
    try:
        np.zeros((100000, 100000), dtype=np.float64)
        sample = {"raised": False}
    except MemoryError as exc:                                          # noqa: B014
        sample = {"raised": True, **describe(exc),
                  "shape": list(getattr(exc, "shape", [])),
                  "dtype": str(getattr(exc, "dtype", "")),
                  "total_size": getattr(exc, "_total_size", None),
                  "args_len": len(exc.args)}
    host["sample"] = sample

    save("01_host.json", host)
    print(json.dumps({key: host[key] for key in ("kernel", "python", "uid", "cpus",
                                                 "mem_total_kb")}, indent=1))
    print("rlimits DATA/AS:", host["rlimits"]["RLIMIT_DATA"], host["rlimits"]["RLIMIT_AS"])
    print("numpy:", host["numpy"]["version"], host["numpy"]["array_memory_error_qualname"],
          "->", host["numpy"]["array_memory_error_name"])
    print("sample:", host["sample"]["class"], host["sample"]["module"],
          host["sample"]["message"][:80], "total", host["sample"]["total_size"])
    print("baseline:", host["baseline"])


def version_of(module_name: str):
    try:
        module = __import__(module_name)
    except Exception:                                           # noqa: BLE001 - optional
        return None
    return getattr(module, "__version__", None)


if __name__ == "__main__":
    main()
