"""Why -X faulthandler prints for the main thread and nothing for a 64 KiB worker.

The alternate signal stack is a per-thread setting. CPython allocates one buffer and calls
sigaltstack() in the thread that enables the handler (the main thread at startup); a new thread
starts with SS_DISABLE, so when its own stack has overflowed into the guard page the kernel has
no stack to deliver the signal on and the handler never runs. Installing an alternate stack in
the worker makes the same crash print.

    python3 probes/14_faulthandler_stack.py    # writes results/14_faulthandler_stack.json
"""
from __future__ import annotations

import json

from common import run_py, save

QUERY = """import ctypes, json, threading
libc = ctypes.CDLL(None)
class stack_t(ctypes.Structure):
    _fields_ = [("ss_sp", ctypes.c_void_p), ("ss_flags", ctypes.c_int),
                ("ss_size", ctypes.c_size_t)]
libc.sigaltstack.argtypes = [ctypes.POINTER(stack_t), ctypes.POINTER(stack_t)]
libc.malloc.restype = ctypes.c_void_p
libc.malloc.argtypes = [ctypes.c_size_t]
INSTALL = {install}
STACK = {stack}
DEPTH = {depth}
def report():
    st = stack_t()
    libc.sigaltstack(None, ctypes.byref(st))
    print(json.dumps({{"ss_sp_zero": not st.ss_sp, "ss_flags": st.ss_flags,
                      "ss_size": st.ss_size}}), flush=True)
{worker_body}
"""

MAIN_BODY = """report()
if DEPTH:
    a = []
    for _ in range(DEPTH):
        a = [a]
    print(len(repr(a)), flush=True)
print("parent", flush=True)
"""

WORKER_BODY = """threading.stack_size(STACK)
def worker():
    if INSTALL:
        buffer = libc.malloc(65536)
        st = stack_t(ctypes.c_void_p(buffer), 0, 65536)
        rc = libc.sigaltstack(ctypes.byref(st), None)
        print(json.dumps({{"install_rc": rc}}), flush=True)
    report()
    a = []
    for _ in range(DEPTH):
        a = [a]
    print(len(repr(a)), flush=True)
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent", flush=True)
"""


def query(install: bool, stack: int, depth: int, worker: bool = True,
          args: tuple = ()) -> dict:
    body = (WORKER_BODY if worker else MAIN_BODY).format(install=install, stack=stack,
                                                         depth=depth)
    code = QUERY.format(install=install, stack=stack, depth=depth, worker_body=body)
    result = run_py(code, args=args)
    lines = result["stdout"].splitlines()
    parsed = [json.loads(line) for line in lines if line.startswith("{")]
    first = next((row for row in parsed if "ss_flags" in row), None)
    install = next((row for row in parsed if "install_rc" in row), None)
    stderr = result["stderr"]
    return {"returncode": result["returncode"], "signal": result["signal"],
            "shell_code": result["shell_code"], "query": first, "install": install,
            "stderr_first": stderr.splitlines()[0] if stderr else "",
            "stderr_len": len(stderr),
            "stderr_has_current_thread": "Current thread" in stderr,
            "stdout_last": lines[-1] if lines else ""}


def signature(record: dict) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


def cell(fn, runs: int = 5) -> dict:
    samples = [fn() for _ in range(runs)]
    record = dict(samples[0])
    record["identical_runs"] = sum(1 for sample in samples
                                   if signature(sample) == signature(samples[0]))
    record["runs"] = runs
    return record


def main() -> None:
    cells = {
        "main_without_handler": cell(
            lambda: query(False, 65536, 0, worker=False, args=())),
        "main_with_handler": cell(
            lambda: query(False, 65536, 0, worker=False, args=("-X", "faulthandler"))),
        "worker_with_handler": cell(
            lambda: query(False, 65536, 1000, args=("-X", "faulthandler"))),
        "worker_with_handler_and_altstack": cell(
            lambda: query(True, 65536, 1000, args=("-X", "faulthandler"))),
    }
    for key, record in cells.items():
        q = record["query"] or {}
        print(f"{key:34} signal={record['signal']} query flags={q.get('ss_flags')} "
              f"size={q.get('ss_size')} sp_zero={q.get('ss_sp_zero')} "
              f"stderr_first={record['stderr_first'][:48]!r} len={record['stderr_len']} "
              f"identical={record['identical_runs']}/5")
    main_alt = cells["main_with_handler"]["query"]
    payload = {
        "meta": {"cells": len(cells), "runs_each": 5,
                 "ss_disable_flag": cells["worker_with_handler"]["query"]["ss_flags"],
                 "main_alt_stack_bytes": main_alt["ss_size"],
                 "installed_alt_stack_bytes": 65536,
                 "size_lines": [1345, 1358]},
        "cells": cells,
    }
    save("14_faulthandler_stack.json", payload)
    print("saved 14_faulthandler_stack.json")


if __name__ == "__main__":
    main()
