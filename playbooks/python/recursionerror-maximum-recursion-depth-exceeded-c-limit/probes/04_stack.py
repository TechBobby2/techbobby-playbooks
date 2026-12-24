"""Where the real stack ends: thread stack size x nesting depth, and SIGSEGV before RecursionError.

    python3 probes/04_stack.py    # writes results/04_stack.json
"""
from __future__ import annotations

import json

from common import last_json, run_py, save

THREAD_CODE = """import json, threading
threading.stack_size({stack})
DEPTH = {depth}
def worker():
    a = []
    for _ in range(DEPTH):
        a = [a]
    print(len(repr(a)))
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent")
"""

PURE_THREAD_CODE = """import json, sys, threading
threading.stack_size({stack})
LIMIT = {limit}
def worker():
    if LIMIT:
        sys.setrecursionlimit(LIMIT)
    def probe(n=0):
        try:
            return probe(n + 1)
        except RecursionError as exc:
            return n, str(exc)
    deepest, message = probe()
    print(json.dumps({{"deepest": deepest, "message": message, "limit": sys.getrecursionlimit()}}))
t = threading.Thread(target=worker)
t.start(); t.join()
"""

MAIN_CODE = """import json
DEPTH = {depth}
a = []
for _ in range(DEPTH):
    a = [a]
try:
    print(len(repr(a)))
except RecursionError as exc:
    print(json.dumps({{"type": type(exc).__name__, "message": str(exc)}}))
"""


def classify(result: dict) -> str:
    if result["signal"]:
        return "signal"
    if "RecursionError" in result["stderr"] or "maximum recursion depth exceeded" in result["stdout"]:
        return "recursion-error"
    lines = result["stdout"].splitlines()
    if result["returncode"] == 0 and lines and lines[0].strip().isdigit():
        return "ok"
    return "other"


def thread_depth(stack: int, depth: int, args: tuple = ()) -> dict:
    result = run_py(THREAD_CODE.format(stack=stack, depth=depth), args=args)
    out = {"returncode": result["returncode"], "signal": result["signal"],
           "shell_code": result["shell_code"], "stdout": result["stdout"],
           "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
           "outcome": classify(result)}
    return out


def main_depth(depth: int, stack_kb: int | None = None, args: tuple = ()) -> dict:
    result = run_py(MAIN_CODE.format(depth=depth), args=args, stack_kb=stack_kb)
    out = {"returncode": result["returncode"], "signal": result["signal"],
           "shell_code": result["shell_code"], "stdout": result["stdout"],
           "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
           "outcome": classify(result)}
    return out


def signature(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "stdout"},
                      sort_keys=True, ensure_ascii=False)


def search_thread(stack: int) -> tuple[int, int]:
    lo, hi = 1, 9990
    if thread_depth(stack, lo)["outcome"] != "ok":
        raise SystemExit(f"stack {stack}: depth 1 not ok")
    if thread_depth(stack, hi)["outcome"] == "ok":
        raise SystemExit(f"stack {stack}: still ok at {hi}")
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if thread_depth(stack, mid)["outcome"] == "ok":
            lo = mid
        else:
            hi = mid
    return lo, hi


def main() -> None:
    stacks = [32768, 65536, 131072, 262144, 524288, 1048576]
    cells = {}
    for stack in stacks:
        lo, hi = search_thread(stack)
        ok_runs = [thread_depth(stack, lo) for _ in range(5)]
        crash_runs = [thread_depth(stack, hi) for _ in range(5)]
        cells[str(stack)] = {
            "stack_bytes": stack, "stack_kib": stack // 1024,
            "max_ok_depth": lo, "first_crash_depth": hi,
            "ok_outcome": ok_runs[0]["outcome"],
            "crash_outcome": crash_runs[0]["outcome"],
            "crash_signal": crash_runs[0]["signal"],
            "crash_shell_code": crash_runs[0]["shell_code"],
            "ok_identical_runs": sum(1 for r in ok_runs if signature(r) == signature(ok_runs[0])),
            "crash_identical_runs": sum(1 for r in crash_runs
                                        if signature(r) == signature(crash_runs[0])),
            "runs_each": 5,
        }
        print(f"stack {stack // 1024:4d} KiB: ok<={lo:<5} crash>={hi:<5} "
              f"signal={crash_runs[0]['signal']} shell={crash_runs[0]['shell_code']} "
              f"identical {cells[str(stack)]['ok_identical_runs']}/5 "
              f"{cells[str(stack)]['crash_identical_runs']}/5")

    lo, hi = 1, 9990
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if main_depth(mid, stack_kb=512)["outcome"] == "ok":
            lo = mid
        else:
            hi = mid
    main_ok = [main_depth(lo, stack_kb=512) for _ in range(5)]
    main_crash = [main_depth(hi, stack_kb=512) for _ in range(5)]
    cells["main_ulimit_512"] = {
        "stack_bytes": 524288, "stack_kib": 512, "max_ok_depth": lo,
        "first_crash_depth": hi, "ok_outcome": main_ok[0]["outcome"],
        "crash_outcome": main_crash[0]["outcome"], "crash_signal": main_crash[0]["signal"],
        "crash_shell_code": main_crash[0]["shell_code"],
        "ok_identical_runs": sum(1 for r in main_ok if signature(r) == signature(main_ok[0])),
        "crash_identical_runs": sum(1 for r in main_crash
                                    if signature(r) == signature(main_crash[0])),
        "runs_each": 5,
    }
    print(f"main ulimit 512 KiB: ok<={lo} crash>={hi} "
          f"identical {cells['main_ulimit_512']['ok_identical_runs']}/5 "
          f"{cells['main_ulimit_512']['crash_identical_runs']}/5")

    singles = {}

    def rep(fn):
        runs = [fn() for _ in range(5)]
        record = dict(runs[0])
        record["identical_runs"] = sum(1 for r in runs if signature(r) == signature(runs[0]))
        record["runs"] = 5
        return record

    singles["thread_1048576_at_9997"] = {
        "record": rep(lambda: thread_depth(1048576, 9997)), "depth": 9997,
        "stack_bytes": 1048576}
    singles["thread_2097152_at_9996"] = {
        "record": rep(lambda: thread_depth(2097152, 9996)), "depth": 9996,
        "stack_bytes": 2097152}
    singles["thread_2097152_at_9997"] = {
        "record": rep(lambda: thread_depth(2097152, 9997)), "depth": 9997,
        "stack_bytes": 2097152}
    singles["main_default_9996"] = {"record": rep(lambda: main_depth(9996)), "depth": 9996}
    singles["main_default_9997"] = {"record": rep(lambda: main_depth(9997)), "depth": 9997}
    singles["main_ulimit_512_at_5000"] = {
        "record": rep(lambda: main_depth(5000, stack_kb=512)), "depth": 5000, "stack_kb": 512}
    singles["main_ulimit_512_faulthandler"] = {
        "record": rep(lambda: main_depth(5000, stack_kb=512, args=("-X", "faulthandler"))),
        "depth": 5000, "stack_kb": 512}
    singles["thread_65536_faulthandler"] = {
        "record": rep(lambda: thread_depth(65536, 1000, args=("-X", "faulthandler"))),
        "depth": 1000, "stack_bytes": 65536}
    for key, cell in singles.items():
        record = cell["record"]
        print(f"{key:32} outcome={record['outcome']:<15} signal={record['signal']} "
              f"rc={record['returncode']} stderr={record['stderr_first'][:60]!r}")

    pure = {}
    for key, stack, limit in (("thread_32768_limit_1000", 32768, 0),
                              ("thread_32768_limit_50000", 32768, 50000),
                              ("thread_65536_limit_100000", 65536, 100000)):
        runs = []
        for _ in range(5):
            result = run_py(PURE_THREAD_CODE.format(stack=stack, limit=limit))
            data = last_json(result["stdout"]) or {}
            data.update({"returncode": result["returncode"], "signal": result["signal"],
                         "shell_code": result["shell_code"]})
            runs.append(data)
        pure[key] = {
            "stack_bytes": stack, "limit_set": limit or 1000,
            "deepest": runs[0].get("deepest"), "message": runs[0].get("message"),
            "signal": runs[0].get("signal"), "returncode": runs[0].get("returncode"),
            "identical_runs": sum(1 for r in runs if signature(r) == signature(runs[0])),
        }
        print(f"pure {key:28} deepest={runs[0].get('deepest')} signal={runs[0].get('signal')} "
              f"rc={runs[0].get('returncode')} identical={pure[key]['identical_runs']}/5")

    ordered = [cells[str(stack)] for stack in stacks]
    slope_num = ordered[-1]["max_ok_depth"] - ordered[-3]["max_ok_depth"]
    slope_den = ordered[-1]["stack_bytes"] - ordered[-3]["stack_bytes"]
    bytes_per_level = round(slope_den / slope_num, 1)
    reserve = round(ordered[-3]["stack_bytes"] / bytes_per_level
                    - ordered[-3]["max_ok_depth"])
    c_limit_depth = 9997
    needed_stack = round((c_limit_depth + reserve) * bytes_per_level)
    derived = {"bytes_per_level": bytes_per_level, "reserve_levels": reserve,
               "safe_stack_for_9997_bytes": needed_stack,
               "safe_stack_for_9997_kib": round(needed_stack / 1024)}
    print("derived:", derived)

    payload = {"meta": {"cells": len(cells), "runs_each": 5,
                        "stacks": [s // 1024 for s in stacks],
                        "thread_cells": len(stacks), "main_cells": 1},
               "cells": cells, "singles": singles, "pure_python": pure, "derived": derived}
    save("04_stack.json", payload)
    print("saved 04_stack.json")


if __name__ == "__main__":
    main()
