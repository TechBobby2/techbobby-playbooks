"""What sys.setrecursionlimit() changes: the Python frame limit, not the C-stack crash.

A 512 KiB thread at limit 100 still dies on repr() of a 5,000-deep list, and a 512 KiB
thread at limit 90,000 finishes 89,995 pure-Python calls without a signal.

    python3 probes/16_limit_direction.py    # writes results/16_limit_direction.json
"""
from __future__ import annotations

import json

from common import last_json, run_py, save

REPR_CODE = """import json, sys, threading
threading.stack_size({stack})
LIMIT = {limit}
DEPTH = {depth}
def worker():
    sys.setrecursionlimit(LIMIT)
    a = []
    for _ in range(DEPTH):
        a = [a]
    print(json.dumps({{"length": len(repr(a))}}))
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent")
"""

PURE_CODE = """import json, sys, threading
threading.stack_size({stack})
LIMIT = {limit}
def worker():
    sys.setrecursionlimit(LIMIT)
    def probe(n=0):
        try:
            return probe(n + 1)
        except RecursionError as exc:
            return n, str(exc)
    deepest, message = probe()
    print(json.dumps({{"deepest": deepest, "limit": sys.getrecursionlimit(),
                      "message": message}}))
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent")
"""

CELLS = [
    ("thread_524288_limit_100_repr_200", "repr", 524288, 100, 200,
     "512 KiB thread, limit 100, repr() of a list nested 200 deep"),
    ("thread_524288_limit_100_repr_2701", "repr", 524288, 100, 2701,
     "512 KiB thread, limit 100, repr() of a list nested 2701 deep"),
    ("thread_524288_limit_100_repr_2702", "repr", 524288, 100, 2702,
     "512 KiB thread, limit 100, repr() of a list nested 2702 deep"),
    ("thread_524288_limit_100_repr_5000", "repr", 524288, 100, 5000,
     "512 KiB thread, limit 100, repr() of a list nested 5000 deep"),
    ("thread_524288_limit_90000_repr_2701", "repr", 524288, 90000, 2701,
     "512 KiB thread, limit 90,000, repr() of a list nested 2701 deep"),
    ("thread_524288_limit_90000_repr_2702", "repr", 524288, 90000, 2702,
     "512 KiB thread, limit 90,000, repr() of a list nested 2702 deep"),
    ("thread_524288_limit_100_pure", "pure", 524288, 100, None,
     "512 KiB thread, limit 100, pure-Python recursion"),
    ("thread_524288_limit_90000_pure", "pure", 524288, 90000, None,
     "512 KiB thread, limit 90,000, pure-Python recursion"),
]


def outcome_of(result: dict, data: dict) -> str:
    if result["signal"]:
        return "signal"
    if data.get("deepest") is not None:
        return "recursion-error"
    if result["returncode"] == 0 and "parent" in result["stdout"].splitlines():
        return "ok"
    return "other"


def run_cell(kind: str, stack: int, limit: int, depth: int | None) -> dict:
    code = (REPR_CODE if kind == "repr" else PURE_CODE).format(
        stack=stack, limit=limit, depth=depth or 0)
    result = run_py(code)
    data = last_json(result["stdout"]) or {}
    record = {
        "returncode": result["returncode"], "signal": result["signal"],
        "shell_code": result["shell_code"],
        "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
        "outcome": outcome_of(result, data),
    }
    if kind == "pure":
        record.update({"deepest": data.get("deepest"), "message": data.get("message"),
                       "limit": data.get("limit")})
    else:
        record.update({"length": data.get("length")})
    return record


def signature(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "length"},
                      sort_keys=True, ensure_ascii=False)


def main() -> None:
    cells = {}
    for key, kind, stack, limit, depth, label in CELLS:
        runs = [run_cell(kind, stack, limit, depth) for _ in range(5)]
        record = dict(runs[0])
        record.update({
            "label": label, "kind": kind, "stack_bytes": stack, "stack_kib": stack // 1024,
            "python_limit": limit, "depth": depth,
            "identical_runs": sum(1 for run in runs if signature(run) == signature(runs[0])),
            "runs": 5,
        })
        cells[key] = record
        print(f"{key:38} outcome={record['outcome']:<15} signal={record['signal']} "
              f"shell={record['shell_code']} rc={record['returncode']} "
              f"deepest={record.get('deepest')} identical={record['identical_runs']}/5")

    payload = {"meta": {"cells": len(cells), "runs_each": 5, "stack_kb": 512,
                        "runs_total": len(cells) * 5},
               "cells": cells}
    save("16_limit_direction.json", payload)
    print("saved 16_limit_direction.json")


if __name__ == "__main__":
    main()
