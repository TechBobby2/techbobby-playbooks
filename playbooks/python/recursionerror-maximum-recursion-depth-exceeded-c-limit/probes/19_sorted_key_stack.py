"""The 8 MiB / 2 MiB stack advice has an exception: a self-recursive sorted(key=...).

sorted([0], key=key), where key() calls sorted([0], key=key) again, spends a large C
stack frame per level. At Python limit 20,000 the 8 MiB main thread dies with SIGSEGV
(shell exit 139), and at the default limit 1,000 a 2 MiB thread dies the same way,
although plain nested repr() is safe on both stacks. Lower limits stop it cleanly:
limit 1,500 on the main thread and limit 400 on a 2 MiB thread raise RecursionError.

    python3 probes/19_sorted_key_stack.py    # writes results/19_sorted_key_stack.json
"""
from __future__ import annotations

import json

from common import last_json, run_py, save

MAIN_CODE = """import json, sys
LIMIT = {limit}
sys.setrecursionlimit(LIMIT)
def key(x):
    return sorted([x], key=key)
try:
    sorted([0], key=key)
    out = {{"ok": True}}
except RecursionError as exc:
    out = {{"ok": False, "type": type(exc).__name__, "message": str(exc),
           "limit": sys.getrecursionlimit()}}
print(json.dumps(out))
"""

THREAD_CODE = """import json, sys, threading
threading.stack_size({stack})
LIMIT = {limit}
def key(x):
    return sorted([x], key=key)
def worker():
    sys.setrecursionlimit(LIMIT)
    try:
        sorted([0], key=key)
        out = {{"ok": True}}
    except RecursionError as exc:
        out = {{"ok": False, "type": type(exc).__name__, "message": str(exc),
               "limit": sys.getrecursionlimit()}}
    print(json.dumps(out))
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent")
"""

CELLS = [
    ("main_8m_limit_20000", "main", 8388608, 20000,
     "8 MiB main thread, limit 20,000, sorted(key=key) recursion"),
    ("main_8m_limit_2000", "main", 8388608, 2000,
     "8 MiB main thread, limit 2,000, sorted(key=key) recursion"),
    ("main_8m_limit_1500", "main", 8388608, 1500,
     "8 MiB main thread, limit 1,500, sorted(key=key) recursion"),
    ("thread_2m_limit_1000", "thread", 2097152, 1000,
     "2 MiB thread, default limit 1,000, sorted(key=key) recursion"),
    ("thread_2m_limit_500", "thread", 2097152, 500,
     "2 MiB thread, limit 500, sorted(key=key) recursion"),
    ("thread_2m_limit_400", "thread", 2097152, 400,
     "2 MiB thread, limit 400, sorted(key=key) recursion"),
    ("thread_8m_limit_1000", "thread", 8388608, 1000,
     "8 MiB thread, default limit 1,000, sorted(key=key) recursion"),
]


def outcome_of(result: dict, data: dict) -> str:
    if result["signal"]:
        return "signal"
    if data.get("ok") is False and data.get("type") == "RecursionError":
        return "recursion-error"
    if data.get("ok") is True:
        return "ok"
    return "other"


def run_cell(mode: str, stack: int, limit: int) -> dict:
    code = (MAIN_CODE if mode == "main" else THREAD_CODE).format(stack=stack, limit=limit)
    result = run_py(code)
    data = last_json(result["stdout"]) or {}
    return {
        "returncode": result["returncode"],
        "signal": result["signal"],
        "shell_code": result["shell_code"],
        "outcome": outcome_of(result, data),
        "message": data.get("message"),
        "limit": data.get("limit", limit),
    }


def signature(record: dict) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False)


def main() -> None:
    cells = {}
    for key, mode, stack, limit, label in CELLS:
        runs = [run_cell(mode, stack, limit) for _ in range(5)]
        record = dict(runs[0])
        record.update({
            "label": label, "mode": mode, "stack_bytes": stack,
            "stack_kib": stack // 1024, "python_limit": limit,
            "identical_runs": sum(1 for run in runs if signature(run) == signature(runs[0])),
            "runs": 5,
        })
        cells[key] = record
        print(f"{key:24} outcome={record['outcome']:<15} signal={record['signal']} "
              f"shell={record['shell_code']} rc={record['returncode']} "
              f"identical={record['identical_runs']}/5")

    payload = {"meta": {"cells": len(cells), "runs_each": 5, "runs_total": len(cells) * 5},
               "cells": cells}
    save("19_sorted_key_stack.json", payload)
    print("saved 19_sorted_key_stack.json")


if __name__ == "__main__":
    main()
