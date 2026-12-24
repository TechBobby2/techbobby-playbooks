"""Stack bytes per nesting level for repr, json.loads, json.dumps, pickle.dumps and a custom
__repr__, and the depth where each ends in SIGSEGV on a thread stack of 64, 128, 256 or 512 KiB.

    python3 probes/13_frames.py    # writes results/13_frames.json
"""
from __future__ import annotations

import json

from common import run_py, save

THREAD_CODE = """import json, pickle, threading
threading.stack_size({stack})
OP = {op!r}
DEPTH = {depth}
def worker():
    if OP == "repr_list":
        a = []
        for _ in range(DEPTH):
            a = [a]
        n = len(repr(a))
    elif OP == "json_loads_array":
        n = len(json.loads("[" * DEPTH + "]" * DEPTH))
    elif OP == "json_dumps_list":
        a = []
        for _ in range(DEPTH):
            a = [a]
        n = len(json.dumps(a))
    elif OP == "pickle_dumps_list":
        a = []
        for _ in range(DEPTH):
            a = [a]
        n = len(pickle.dumps(a))
    elif OP == "custom_repr_node":
        class Node:
            __slots__ = ("child",)
            def __init__(self, child=None):
                self.child = child
            def __repr__(self):
                return "Node(" + repr(self.child) + ")"
        root = None
        for _ in range(DEPTH):
            root = Node(root)
        n = len(repr(root))
    print(n)
t = threading.Thread(target=worker)
t.start(); t.join()
print("parent")
"""

CALLS = [
    ("repr_list", "repr()", "repr() of a nested list",
     "one repr() level per nested list"),
    ("json_loads_array", "json.loads()", "json.loads() of nested arrays",
     "one JSON array per nesting level"),
    ("json_dumps_list", "json.dumps()", "json.dumps() of a nested list",
     "one nested list per level"),
    ("pickle_dumps_list", "pickle.dumps()", "pickle.dumps() of a nested list",
     "one nested list per level, two C entries"),
    ("custom_repr_node", "custom __repr__", "a custom __repr__ that reprs its child",
     "one Node.__repr__ level per node"),
]
STACKS = [65536, 131072, 262144, 524288]


def classify(result: dict) -> str:
    if result["signal"]:
        return "signal"
    lines = result["stdout"].splitlines()
    if "maximum recursion depth exceeded" in result["stderr"]:
        return "recursion-error"
    if result["returncode"] == 0 and lines and lines[0].strip().isdigit():
        return "ok"
    return "other"


def thread_depth(op: str, stack: int, depth: int) -> dict:
    result = run_py(THREAD_CODE.format(stack=stack, op=op, depth=depth))
    return {"returncode": result["returncode"], "signal": result["signal"],
            "shell_code": result["shell_code"], "stdout": result["stdout"],
            "stderr_first": result["stderr"].splitlines()[0] if result["stderr"] else "",
            "outcome": classify(result)}


def signature(record: dict) -> str:
    return json.dumps({k: v for k, v in record.items() if k != "stdout"},
                      sort_keys=True, ensure_ascii=False)


def search(op: str, stack: int, high: int = 20000) -> tuple[int, int]:
    lo = 1
    if thread_depth(op, stack, lo)["outcome"] != "ok":
        raise SystemExit(f"{op} {stack}: depth 1 not ok")
    if thread_depth(op, stack, high)["outcome"] == "ok":
        raise SystemExit(f"{op} {stack}: still ok at {high}")
    while lo + 1 < high:
        mid = (lo + high) // 2
        if thread_depth(op, stack, mid)["outcome"] == "ok":
            lo = mid
        else:
            high = mid
    return lo, high


def slope_pair(a: dict, b: dict) -> float:
    return (a["stack_bytes"] - b["stack_bytes"]) / (a["max_ok_depth"] - b["max_ok_depth"])


def least_squares(cells: list[dict]) -> tuple[float, float]:
    """Fit stack_bytes = slope * max_ok_depth + intercept across the four stacks."""
    xs = [cell["max_ok_depth"] for cell in cells]
    ys = [cell["stack_bytes"] for cell in cells]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return slope, my - slope * mx


def main() -> None:
    calls = {}
    runs_total = 0
    for op, short, label, levels in CALLS:
        stacks = {}
        for stack in STACKS:
            lo, hi = search(op, stack)
            ok_runs = [thread_depth(op, stack, lo) for _ in range(5)]
            crash_runs = [thread_depth(op, stack, hi) for _ in range(5)]
            runs_total += 10
            stacks[str(stack)] = {
                "stack_bytes": stack, "stack_kib": stack // 1024,
                "max_ok_depth": lo, "first_crash_depth": hi,
                "ok_outcome": ok_runs[0]["outcome"], "crash_outcome": crash_runs[0]["outcome"],
                "crash_signal": crash_runs[0]["signal"],
                "crash_shell_code": crash_runs[0]["shell_code"],
                "ok_identical_runs": sum(1 for r in ok_runs
                                         if signature(r) == signature(ok_runs[0])),
                "crash_identical_runs": sum(1 for r in crash_runs
                                            if signature(r) == signature(crash_runs[0])),
                "runs_each": 5,
            }
            print(f"{op:20} {stack // 1024:4d} KiB: ok<={lo:<5} crash>={hi:<5} "
                  f"signal={crash_runs[0]['signal']} shell={crash_runs[0]['shell_code']} "
                  f"identical {stacks[str(stack)]['ok_identical_runs']}/5 "
                  f"{stacks[str(stack)]['crash_identical_runs']}/5")
        cells = [stacks[str(stack)] for stack in STACKS]
        pairs = [slope_pair(cells[i], cells[j])
                 for i in range(len(cells)) for j in range(i + 1, len(cells))]
        slope_ls, intercept = least_squares(cells)
        bytes_per_level = round(slope_ls)
        reserve = round(intercept / slope_ls)
        errors = [round(cell["stack_bytes"] / bytes_per_level - reserve) - cell["max_ok_depth"]
                  for cell in cells]
        calls[op] = {
            "label": label, "short": short, "levels": levels, "stacks": stacks,
            "bytes_per_level": bytes_per_level, "slope_ls": round(slope_ls, 3),
            "reserve_levels": reserve, "reserve_ls": round(intercept / slope_ls, 2),
            "fit_errors": errors, "fit_max_deviation": max(abs(e) for e in errors),
            "bytes_per_level_pairs_min": round(min(pairs), 1),
            "bytes_per_level_pairs_max": round(max(pairs), 1),
        }
        print(f"  -> {slope_ls:.3f} B/level (rounded {bytes_per_level}, pairs "
              f"{min(pairs):.1f}-{max(pairs):.1f}), reserve {intercept / slope_ls:.2f} "
              f"(rounded {reserve}), fit errors {errors}")

    payload = {"meta": {"calls": len(CALLS), "stacks_kib": [s // 1024 for s in STACKS],
                        "cells": len(CALLS) * len(STACKS), "runs_each": 5,
                        "runs_boundary": runs_total},
               "calls": calls}
    save("13_frames.json", payload)
    print("saved 13_frames.json")


if __name__ == "__main__":
    main()
