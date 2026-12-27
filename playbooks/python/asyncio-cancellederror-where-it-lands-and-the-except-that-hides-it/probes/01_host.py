"""Host, interpreter and asyncio facts for the CancelledError run.

    python3 probes/01_host.py    # writes results/01_host.json
"""
from __future__ import annotations

import asyncio
import builtins
import concurrent.futures
import json
import os
import platform

from common import save


def main() -> None:
    policy = asyncio.get_event_loop_policy()
    cancelled = asyncio.CancelledError
    cf_cancelled = concurrent.futures.CancelledError
    host = {
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "python_implementation": platform.python_implementation(),
        "libc": " ".join(platform.libc_ver()) if platform.libc_ver() else "glibc",
        "cpus": os.cpu_count(),
        "mem_total_kb": os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // 1024,
        "uid": os.getuid(), "euid": os.geteuid(), "gid": os.getgid(),
        "pid": os.getpid(), "ppid": os.getppid(),
        "hostname": platform.node(),
        "asyncio": {
            "module": asyncio.__name__,
            "policy": type(policy).__name__,
            "loop_class": type(policy.new_event_loop()).__name__,
            "task_class": asyncio.Task.__module__ + "." + asyncio.Task.__name__,
            "has_cancel": hasattr(asyncio.Task, "cancel"),
            "has_cancelled": hasattr(asyncio.Task, "cancelled"),
            "has_cancelling": hasattr(asyncio.Task, "cancelling"),
            "has_uncancel": hasattr(asyncio.Task, "uncancel"),
            "has_timeout": hasattr(asyncio, "timeout"),
            "has_taskgroup": hasattr(asyncio, "TaskGroup"),
        },
        "exceptions": {
            "cancelled_mro": " -> ".join(cls.__name__ for cls in cancelled.__mro__),
            "cancelled_module": cancelled.__module__,
            "cancelled_is_baseexception": issubclass(cancelled, BaseException),
            "cancelled_is_exception": issubclass(cancelled, Exception),
            "cancelled_is_concurrent": cancelled is cf_cancelled,
            "cf_cancelled_mro": " -> ".join(cls.__name__ for cls in cf_cancelled.__mro__),
            "timeout_is_builtin": asyncio.TimeoutError is TimeoutError,
            "timeout_module": TimeoutError.__module__,
            "base_exception_group": hasattr(builtins, "BaseExceptionGroup"),
            "exception_group": hasattr(builtins, "ExceptionGroup"),
        },
        "versions": {
            "pytest": version_of("pytest"),
            "pyflakes": version_of("pyflakes"),
        },
    }
    try:
        asyncio.get_running_loop()
        host["asyncio"]["running_loop_here"] = True
    except RuntimeError:
        host["asyncio"]["running_loop_here"] = False
    # What a task reports before and after a real cancel, measured once here for the record.
    async def probe() -> dict:
        started = {}

        async def worker():
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                task = asyncio.current_task()
                started["caught"] = True
                started["cancelling"] = task.cancelling()
                raise

        task = asyncio.create_task(worker())
        await asyncio.sleep(0)
        started["before_cancelled"] = task.cancelled()
        started["before_cancelling"] = task.cancelling()
        started["cancel_return"] = task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            started["after_cancelled"] = task.cancelled()
            started["after_cancelling"] = task.cancelling()
        return started

    host["sample"] = asyncio.run(probe())
    save("01_host.json", host)
    print(json.dumps({key: host[key] for key in
                      ("kernel", "python", "uid", "cpus", "mem_total_kb")}, indent=1))
    print("cancelled mro:", host["exceptions"]["cancelled_mro"])
    print("sample:", host["sample"])


def version_of(module_name: str) -> str | None:
    try:
        module = __import__(module_name)
    except Exception:                                           # noqa: BLE001 - optional
        return None
    return getattr(module, "__version__", None)


if __name__ == "__main__":
    main()
