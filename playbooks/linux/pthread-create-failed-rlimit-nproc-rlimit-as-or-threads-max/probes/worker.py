"""Run one cell of the thread ceiling matrix in a fresh process and print one JSON line.

    python3 probes/worker.py <cell-name>

Each process starts with one thread. The cell's resource limits are applied here, then the
scenario runs. Nothing is shared between runs except the machine: the per-UID thread count
that /proc reports includes the shell, the runner and this worker (recorded as
uid_threads_before).
"""
from __future__ import annotations

import glob
import json
import os
import resource
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cells  # noqa: E402  - after probes/ is on the path for the sibling table


def status() -> dict:
    out = {"threads": None, "vmsize_kb": None, "vmpeak_kb": None, "vmrss_kb": None}
    with open("/proc/self/status", encoding="utf-8") as handle:
        for line in handle:
            if line.startswith("Threads:"):
                out["threads"] = int(line.split()[1])
            elif line.startswith("VmSize:"):
                out["vmsize_kb"] = int(line.split()[1])
            elif line.startswith("VmPeak:"):
                out["vmpeak_kb"] = int(line.split()[1])
            elif line.startswith("VmRSS:"):
                out["vmrss_kb"] = int(line.split()[1])
    return out


def maps_count() -> int:
    with open("/proc/self/maps", encoding="utf-8") as handle:
        return sum(1 for _ in handle)


def arena_heaps() -> tuple[int, int]:
    """Count the anonymous PROT_NONE mappings a glibc malloc heap reserves.

    A new arena heap is one mmap of HEAP_MAX_SIZE (64 MiB on x86_64) that stays
    PROT_NONE except for the usable part; in /proc/self/maps it is an anonymous
    ---p region of at least 32 MiB. Returns (count, total_kb).
    """
    count = 0
    total_kb = 0
    with open("/proc/self/maps", encoding="utf-8") as handle:
        for line in handle:
            parts = line.split()
            if len(parts) != 5 or not parts[1].startswith("---p"):
                continue
            start, end = (int(part, 16) for part in parts[0].split("-"))
            size = end - start
            if size >= 32 * 1024 * 1024:
                count += 1
                total_kb += size // 1024
    return count, total_kb


def uid_threads(uid: int | None = None) -> int:
    """Threads owned by the real UID across every process in this PID namespace."""
    wanted = str(os.getuid() if uid is None else uid)
    total = 0
    for path in glob.glob("/proc/[0-9]*/status"):
        try:
            with open(path, encoding="utf-8") as handle:
                text = handle.read()
        except OSError:
            continue
        real_uid = None
        count = 0
        for line in text.splitlines():
            if line.startswith("Uid:"):
                real_uid = line.split()[1]
            elif line.startswith("Threads:"):
                count = int(line.split()[1])
        if real_uid == wanted:
            total += count
    return total


def fill(cap: int = 1000) -> dict:
    events: list[threading.Event] = []
    threads: list[threading.Thread] = []
    error = None
    started = time.perf_counter()
    try:
        while len(threads) < cap:
            event = threading.Event()
            events.append(event)
            thread = threading.Thread(target=event.wait, args=(60,), daemon=True)
            thread.start()
            threads.append(thread)
    except Exception as exc:  # noqa: BLE001 - the exception type is the measurement
        error = {"type": type(exc).__name__, "message": str(exc),
                 "errno": getattr(exc, "errno", None)}
    return {"events": events, "threads": threads, "error": error,
            "duration_ms": (time.perf_counter() - started) * 1000.0}


def apply_cell(cell: dict) -> None:
    if cell.get("nproc") is not None:
        resource.setrlimit(resource.RLIMIT_NPROC, (cell["nproc"], cell["nproc"]))
    if cell.get("as_limit") is not None:
        resource.setrlimit(resource.RLIMIT_AS, (cell["as_limit"], cell["as_limit"]))
    if cell.get("stack") is not None:
        threading.stack_size(cell["stack"])


def run(cell: dict) -> dict:
    name = cell["name"]
    scenario = cell["scenario"]
    before = status()
    uid_before = uid_threads()
    heaps_before, heap_kb_before = arena_heaps()
    record: dict = {
        "cell": name,
        "group": cell["group"],
        "scenario": scenario,
        "uid_threads_before": uid_before,
        "threads_before": before["threads"],
        "vmsize_kb_before": before["vmsize_kb"],
        "maps_before": maps_count(),
        "arena_heaps_before": heaps_before,
        "arena_heap_kb_before": heap_kb_before,
        "env_arena_max": os.environ.get("MALLOC_ARENA_MAX"),
        "error_type": None,
        "error_message": None,
        "errno": None,
        "created": 0,
    }
    apply_cell(cell)
    started = time.perf_counter()

    if scenario in ("fill", "fill_recover"):
        result = fill(cell.get("cap", 1000))
        record["created"] = len(result["threads"])
        record["duration_ms"] = result["duration_ms"]
        if result["error"]:
            record["error_type"] = result["error"]["type"]
            record["error_message"] = result["error"]["message"]
            record["errno"] = result["error"]["errno"]
        after = status()
        record["threads_after"] = after["threads"]
        record["vmsize_kb_after"] = after["vmsize_kb"]
        record["maps_after"] = maps_count()
        record["delta_kb"] = after["vmsize_kb"] - before["vmsize_kb"]
        if result["threads"]:
            record["delta_per_thread_kb"] = round(record["delta_kb"] / len(result["threads"]), 1)
            record["maps_per_thread"] = round((record["maps_after"] - record["maps_before"])
                                              / len(result["threads"]), 2)
        if scenario == "fill_recover":
            free_n = int(cell.get("value", 1))
            free_n = min(free_n, len(result["threads"]))
            for event in result["events"][:free_n]:
                event.set()
            for thread in result["threads"][:free_n]:
                thread.join(timeout=10)
            record["freed"] = free_n
            record["threads_after_free"] = status()["threads"]
            record["vmsize_kb_after_free"] = status()["vmsize_kb"]
            restarted = 0
            restart_error = None
            restart_events: list[threading.Event] = []
            try:
                for _ in range(free_n):
                    event = threading.Event()
                    restart_events.append(event)
                    thread = threading.Thread(target=event.wait, args=(60,), daemon=True)
                    thread.start()
                    restarted += 1
            except Exception as exc:  # noqa: BLE001
                restart_error = {"type": type(exc).__name__, "message": str(exc),
                                 "errno": getattr(exc, "errno", None)}
            record["recovered"] = restarted
            record["recover_error_type"] = restart_error["type"] if restart_error else None
            record["recover_error_message"] = restart_error["message"] if restart_error else None
            record["threads_after_recover"] = status()["threads"]

    elif scenario == "measure":
        want = int(cell.get("value", 10))
        events = []
        threads = []
        for _ in range(want):
            event = threading.Event()
            events.append(event)
            thread = threading.Thread(target=event.wait, args=(60,), daemon=True)
            thread.start()
            threads.append(thread)
        record["created"] = len(threads)
        record["duration_ms"] = (time.perf_counter() - started) * 1000.0
        after = status()
        record["threads_after"] = after["threads"]
        record["vmsize_kb_after"] = after["vmsize_kb"]
        record["maps_after"] = maps_count()
        record["delta_kb"] = after["vmsize_kb"] - before["vmsize_kb"]
        record["delta_per_thread_kb"] = round(record["delta_kb"] / want, 1)
        record["maps_per_thread"] = round((record["maps_after"] - record["maps_before"]) / want, 2)

    elif scenario in ("fork", "subprocess", "start_new_thread", "pthread", "threadpool",
                      "asyncio_to_thread", "asyncio_sleep"):
        result = fill(cell.get("cap", 1000))
        record["created"] = len(result["threads"])
        if result["error"]:
            record["error_type"] = result["error"]["type"]
            record["error_message"] = result["error"]["message"]
            record["errno"] = result["error"]["errno"]
        action_started = time.perf_counter()
        if scenario == "fork":
            try:
                pid = os.fork()
                if pid == 0:
                    os._exit(0)
                os.waitpid(pid, 0)
                record["action"] = "ok"
            except Exception as exc:  # noqa: BLE001
                record["action"] = "raised"
                record["action_error_type"] = type(exc).__name__
                record["action_error_message"] = str(exc)
                record["action_errno"] = getattr(exc, "errno", None)
        elif scenario == "subprocess":
            import subprocess
            try:
                done = subprocess.run(["/bin/true"], timeout=30, capture_output=True)
                record["action"] = "ok"
                record["action_returncode"] = done.returncode
            except Exception as exc:  # noqa: BLE001
                record["action"] = "raised"
                record["action_error_type"] = type(exc).__name__
                record["action_error_message"] = str(exc)
                record["action_errno"] = getattr(exc, "errno", None)
        elif scenario == "start_new_thread":
            import _thread
            try:
                _thread.start_new_thread(time.sleep, (30,))
                record["action"] = "ok"
            except Exception as exc:  # noqa: BLE001
                record["action"] = "raised"
                record["action_error_type"] = type(exc).__name__
                record["action_error_message"] = str(exc)
                record["action_errno"] = getattr(exc, "errno", None)
        elif scenario == "pthread":
            import ctypes
            libc = ctypes.CDLL(None, use_errno=True)
            callback_type = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)
            callback = callback_type(lambda _arg: None)
            tid = ctypes.c_ulong()
            rc = libc.pthread_create(ctypes.byref(tid), None, callback, None)
            record["action"] = "returned"
            record["pthread_return"] = int(rc)
        elif scenario == "threadpool":
            import concurrent.futures
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                future = executor.submit(lambda: 1)
                record["action"] = "ok"
                record["action_result"] = future.result(timeout=2)
            except Exception as exc:  # noqa: BLE001
                record["action"] = "raised"
                record["action_error_type"] = type(exc).__name__
                record["action_error_message"] = str(exc)
                record["action_errno"] = getattr(exc, "errno", None)
            finally:
                executor.shutdown(wait=False)
        elif scenario == "asyncio_to_thread":
            import asyncio
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(asyncio.to_thread(lambda: 1))
                record["action"] = "ok"
            except Exception as exc:  # noqa: BLE001
                record["action"] = "raised"
                record["action_error_type"] = type(exc).__name__
                record["action_error_message"] = str(exc)
                record["action_errno"] = getattr(exc, "errno", None)
            finally:
                loop.close()
        elif scenario == "asyncio_sleep":
            import asyncio
            loop = asyncio.new_event_loop()
            try:
                loop.run_until_complete(asyncio.sleep(0.01))
                record["action"] = "ok"
            except Exception as exc:  # noqa: BLE001
                record["action"] = "raised"
                record["action_error_type"] = type(exc).__name__
                record["action_error_message"] = str(exc)
            finally:
                loop.close()
        record["action_ms"] = round((time.perf_counter() - action_started) * 1000.0, 1)

    elif scenario in ("bash", "bash_exec"):
        import subprocess
        uid_now = uid_threads()
        offset = 2 if cell.get("value") == 2 else 1
        limit = uid_now + offset
        tail = "true" if scenario == "bash_exec" else "/bin/true; /bin/echo after"
        command = f"ulimit -u {limit}; {tail}"
        action_started = time.perf_counter()
        try:
            done = subprocess.run(["bash", "-c", command], capture_output=True, text=True,
                                  timeout=120)
            record["bash_limit"] = limit
            record["bash_command"] = command
            record["returncode"] = done.returncode
            record["stdout"] = done.stdout
            record["stderr_text"] = done.stderr
            record["stderr_lines"] = len(done.stderr.splitlines())
            record["retry_lines"] = done.stderr.count("fork: retry:")
            record["action"] = "returned"
        except Exception as exc:  # noqa: BLE001
            record["action"] = "raised"
            record["action_error_type"] = type(exc).__name__
            record["action_error_message"] = str(exc)
        record["action_ms"] = round((time.perf_counter() - action_started) * 1000.0, 1)

    elif scenario == "stack_size":
        value = int(cell.get("value", 0))
        try:
            threading.stack_size(value)
            record["action"] = "accepted"
            record["stack_after"] = threading.stack_size()
        except Exception as exc:  # noqa: BLE001
            record["action"] = "rejected"
            record["action_error_type"] = type(exc).__name__
            record["action_error_message"] = str(exc)
        record["action_ms"] = round((time.perf_counter() - started) * 1000.0, 1)

    elif scenario == "control_fork":
        try:
            pid = os.fork()
            if pid == 0:
                os._exit(0)
            os.waitpid(pid, 0)
            record["action"] = "ok"
        except Exception as exc:  # noqa: BLE001
            record["action"] = "raised"
            record["action_error_type"] = type(exc).__name__
            record["action_error_message"] = str(exc)
        record["action_ms"] = round((time.perf_counter() - started) * 1000.0, 1)

    else:
        raise SystemExit(f"unknown scenario {scenario!r}")

    record["uid_threads_after"] = uid_threads()
    heaps_after, heap_kb_after = arena_heaps()
    record["arena_heaps_after"] = heaps_after
    record["arena_heap_kb_after"] = heap_kb_after
    return record


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: worker.py <cell-name>")
    cell = cells.BY_NAME.get(sys.argv[1])
    if cell is None:
        raise SystemExit(f"unknown cell {sys.argv[1]!r}")
    print(json.dumps(run(cell), ensure_ascii=False))


if __name__ == "__main__":
    main()
