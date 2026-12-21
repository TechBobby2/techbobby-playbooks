"""The cells this article measures. One entry per cell; the worker runs one cell per process.

Fields:
    name        the cell id used in results/02_cells.json
    group       nproc | paths | bash | as | measure | control
    scenario    what the worker does (see probes/worker.py)
    nproc       RLIMIT_NPROC soft=hard value to set, or None to leave the inherited limit
    as_limit    RLIMIT_AS soft=hard value in bytes, or None
    stack       threading.stack_size() value in bytes, or None for the default
    arena_max   MALLOC_ARENA_MAX put in the worker's environment, or None
    cap         stop creating threads after this many (default 1000)
    value       argument for stack_size / bash limit scenarios
    command     shell command for the bash scenarios
"""
from __future__ import annotations

CELLS = [
    # ---------------------------------------------------------------- RLIMIT_NPROC
    {"name": "nproc_default", "group": "nproc", "scenario": "fill",
     "desc": "inherited RLIMIT_NPROC, default stack"},
    {"name": "nproc_64", "group": "nproc", "scenario": "fill", "nproc": 64,
     "desc": "RLIMIT_NPROC 64"},
    {"name": "nproc_32", "group": "nproc", "scenario": "fill", "nproc": 32,
     "desc": "RLIMIT_NPROC 32"},
    {"name": "nproc_8", "group": "nproc", "scenario": "fill", "nproc": 8,
     "desc": "RLIMIT_NPROC 8"},
    {"name": "nproc_2", "group": "nproc", "scenario": "fill", "nproc": 2,
     "desc": "RLIMIT_NPROC 2 (already at the limit)"},
    {"name": "nproc_32_stack_64k", "group": "nproc", "scenario": "fill", "nproc": 32,
     "stack": 65536, "desc": "RLIMIT_NPROC 32 with a 64 KiB stack"},
    {"name": "nproc_32_recover1", "group": "nproc", "scenario": "fill_recover",
     "nproc": 32, "value": 1, "desc": "RLIMIT_NPROC 32: end 1 thread, start 1"},
    {"name": "nproc_32_recover10", "group": "nproc", "scenario": "fill_recover",
     "nproc": 32, "value": 10, "desc": "RLIMIT_NPROC 32: end 10 threads, start 10"},

    # ---------------------------------------------------------------- failure paths
    {"name": "path_fork", "group": "paths", "scenario": "fork", "nproc": 32,
     "desc": "os.fork() after 30 threads at RLIMIT_NPROC 32"},
    {"name": "path_subprocess", "group": "paths", "scenario": "subprocess", "nproc": 32,
     "desc": "subprocess.run(['/bin/true']) at the ceiling"},
    {"name": "path_start_new_thread", "group": "paths", "scenario": "start_new_thread",
     "nproc": 32, "desc": "_thread.start_new_thread at the ceiling"},
    {"name": "path_pthread_ctypes", "group": "paths", "scenario": "pthread",
     "nproc": 32, "desc": "libc pthread_create at the ceiling"},
    {"name": "path_threadpool", "group": "paths", "scenario": "threadpool", "nproc": 32,
     "desc": "ThreadPoolExecutor(max_workers=1).submit at the ceiling"},
    {"name": "path_asyncio_to_thread", "group": "paths", "scenario": "asyncio_to_thread",
     "nproc": 32, "desc": "asyncio.to_thread at the ceiling"},
    {"name": "path_asyncio_sleep", "group": "paths", "scenario": "asyncio_sleep",
     "nproc": 32, "desc": "asyncio.sleep(0.01) at the ceiling (no thread needed)"},

    # ---------------------------------------------------------------- bash
    {"name": "bash_at_limit", "group": "bash", "scenario": "bash",
     "desc": "bash sets ulimit -u to the uid thread count, then forks a command"},
    {"name": "bash_above_limit", "group": "bash", "scenario": "bash",
     "value": 2, "desc": "bash sets ulimit -u to the uid thread count + 1, then forks a command"},
    {"name": "bash_exec_last", "group": "bash", "scenario": "bash_exec",
     "desc": "bash sets ulimit -u to the uid thread count and execs its only command"},

    # ---------------------------------------------------------------- RLIMIT_AS, arena capped
    {"name": "as_64m_stack_8m", "group": "as", "scenario": "fill", "as_limit": 67108864,
     "arena_max": 1, "desc": "RLIMIT_AS 64 MB, 8 MB stack, MALLOC_ARENA_MAX=1"},
    {"name": "as_128m_stack_8m", "group": "as", "scenario": "fill", "as_limit": 134217728,
     "arena_max": 1, "desc": "RLIMIT_AS 128 MB, 8 MB stack, MALLOC_ARENA_MAX=1"},
    {"name": "as_256m_stack_8m", "group": "as", "scenario": "fill", "as_limit": 268435456,
     "arena_max": 1, "desc": "RLIMIT_AS 256 MB, 8 MB stack, MALLOC_ARENA_MAX=1"},
    {"name": "as_128m_stack_1m", "group": "as", "scenario": "fill", "as_limit": 134217728,
     "arena_max": 1, "stack": 1048576, "desc": "RLIMIT_AS 128 MB, 1 MB stack"},
    {"name": "as_128m_stack_256k", "group": "as", "scenario": "fill", "as_limit": 134217728,
     "arena_max": 1, "stack": 262144, "desc": "RLIMIT_AS 128 MB, 256 KiB stack"},
    {"name": "as_128m_stack_64k", "group": "as", "scenario": "fill", "as_limit": 134217728,
     "arena_max": 1, "stack": 65536, "desc": "RLIMIT_AS 128 MB, 64 KiB stack"},
    {"name": "as_128m_stack_32k", "group": "as", "scenario": "fill", "as_limit": 134217728,
     "arena_max": 1, "stack": 32768, "desc": "RLIMIT_AS 128 MB, 32 KiB stack (Python's minimum)"},
    {"name": "as_128m_stack_1m_recover1", "group": "as", "scenario": "fill_recover",
     "as_limit": 134217728, "arena_max": 1, "stack": 1048576, "value": 1,
     "desc": "RLIMIT_AS 128 MB, 1 MB stack: end 1 thread, start 1"},
    {"name": "as_arena_default_128m_8m", "group": "as", "scenario": "fill",
     "as_limit": 134217728, "desc": "RLIMIT_AS 128 MB, 8 MB stack, glibc arenas uncapped"},
    {"name": "as_256m_arena_max2_8m", "group": "as", "scenario": "fill",
     "as_limit": 268435456, "arena_max": 2,
     "desc": "RLIMIT_AS 256 MB, 8 MB stack, MALLOC_ARENA_MAX=2"},
    {"name": "as_256m_arena_default_8m", "group": "as", "scenario": "fill",
     "as_limit": 268435456,
     "desc": "RLIMIT_AS 256 MB, 8 MB stack, glibc arenas uncapped"},

    # ---------------------------------------------------------------- per-thread cost
    {"name": "cost_8m_arena", "group": "measure", "scenario": "measure", "value": 10,
     "desc": "VmSize added by 10 threads, 8 MB stack, glibc arenas uncapped"},
    {"name": "cost_8m_arena2", "group": "measure", "scenario": "measure", "value": 10,
     "arena_max": 2, "desc": "VmSize added by 10 threads, 8 MB stack, MALLOC_ARENA_MAX=2"},
    {"name": "cost_1m_arena", "group": "measure", "scenario": "measure", "value": 10,
     "stack": 1048576, "desc": "VmSize added by 10 threads, 1 MB stack, glibc arenas uncapped"},
    {"name": "cost_8m_noarena", "group": "measure", "scenario": "measure", "value": 10,
     "arena_max": 1, "desc": "VmSize added by 10 threads, 8 MB stack, MALLOC_ARENA_MAX=1"},
    {"name": "cost_1m_noarena", "group": "measure", "scenario": "measure", "value": 10,
     "arena_max": 1, "stack": 1048576, "desc": "VmSize added by 10 threads, 1 MB stack, MALLOC_ARENA_MAX=1"},
    {"name": "cost_64k_noarena", "group": "measure", "scenario": "measure", "value": 10,
     "arena_max": 1, "stack": 65536, "desc": "VmSize added by 10 threads, 64 KiB stack, MALLOC_ARENA_MAX=1"},

    # ---------------------------------------------------------------- controls
    {"name": "control_32_threads", "group": "control", "scenario": "measure", "value": 32,
     "desc": "32 threads with inherited limits succeed"},
    {"name": "control_fork", "group": "control", "scenario": "control_fork",
     "desc": "os.fork() with no threads started"},
    {"name": "control_stack_32k", "group": "control", "scenario": "stack_size", "value": 32768,
     "desc": "threading.stack_size(32768) accepted"},
    {"name": "control_stack_16k", "group": "control", "scenario": "stack_size", "value": 16384,
     "desc": "threading.stack_size(16384) rejected"},
    {"name": "control_stack_zero", "group": "control", "scenario": "stack_size", "value": 0,
     "desc": "threading.stack_size(0) resets to the default"},
]

BY_NAME = {cell["name"]: cell for cell in CELLS}
